select * from {{ ref('mart_retention') }}
where retained>observed or observed>enrolled or activated>enrolled or (d7_13_pct is null)<>(observed=0)
   or d7_13_pct not between 0 and 100
