-- One row per delivery, with exactly one outcome. Exact redeliveries do
-- not count twice; conflicting payloads for a single ID are all withheld.
with payloads as (
  select event_id, count(distinct (student_id, event_name, occurred_at)) as variants
  from {{ source('raw','events') }} group by event_id
), ranked as (
  select e.*, p.variants, row_number() over(partition by e.event_id order by e.delivery_id) as seq
  from {{ source('raw','events') }} e join payloads p using(event_id)
)
select r.delivery_id, r.event_id, r.student_id, r.event_name, r.occurred_at,
  case when variants>1 then 'conflicting_id'
       when seq>1 then 'replay'
       when s.student_id is null then 'orphan'
       when event_name not in ('course_open','lesson_start','lesson_complete','quiz_pass') then 'unknown_type'
       when occurred_at < enrolled_at then 'before_signup'
       when occurred_at > timestamp '{{ var("observation_cutoff") }}' then 'future'
       else 'valid' end as outcome
from ranked r left join {{ source('raw','students') }} s using(student_id)
