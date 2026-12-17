select 1 where
  (select count(*) from {{ source('raw','events') }}) <> (select count(*) from {{ ref('event_audit') }})
  or (select count(*) from {{ ref('event_audit') }} where outcome='valid') <> (select count(*) from {{ ref('fct_events') }})
