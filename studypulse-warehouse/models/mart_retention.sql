-- Additive counts, not averages of cohort percentages. BI totals are ratios of sums.
select cohort_week, channel, count(*) as enrolled,
       count(*) filter(where started) as activated,
       count(*) filter(where eligible) as observed,
       count(*) filter(where eligible and returned_in_window) as retained,
       round(100.0 * count(*) filter(where eligible and returned_in_window)
             / nullif(count(*) filter(where eligible),0),2) as d7_13_pct
from {{ ref('learner_activity') }} group by cohort_week,channel
