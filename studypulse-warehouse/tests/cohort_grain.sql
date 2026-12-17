select cohort_week,channel from {{ ref('mart_retention') }} group by cohort_week,channel having count(*)<>1
