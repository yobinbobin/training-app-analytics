select event_id, student_id, event_name, occurred_at
from {{ ref('event_audit') }} where outcome='valid'
