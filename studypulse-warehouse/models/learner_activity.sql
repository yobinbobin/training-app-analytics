-- Grain = one registered learner. Do not lose learners who never emitted an event.
select s.student_id, s.channel, s.course, s.enrolled_at,
       date_trunc('week',s.enrolled_at)::date as cohort_week,
       (s.enrolled_at + interval '14 days' <= timestamp '{{ var("observation_cutoff") }}') as eligible,
       coalesce(bool_or(e.occurred_at >= s.enrolled_at + interval '7 days'
               and e.occurred_at < s.enrolled_at + interval '14 days'), false) as returned_in_window,
       coalesce(bool_or(e.event_name='lesson_start'), false) as started
from {{ source('raw','students') }} s left join {{ ref('fct_events') }} e using(student_id)
where s.enrolled_at <= timestamp '{{ var("observation_cutoff") }}'
group by s.student_id,s.channel,s.course,s.enrolled_at
