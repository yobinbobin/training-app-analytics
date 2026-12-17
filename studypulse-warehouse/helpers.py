import collections
import datetime as dt

CUTOFF=dt.datetime.fromisoformat("2026-11-01T23:59:59")


def oracle(students,events):
    # Independent reference, standard Python only: no reuse of warehouse SQL.
    people = {s:(course,channel,dt.datetime.fromisoformat(enrolled)) for s,course,channel,enrolled in students}
    payload = collections.defaultdict(set)
    for eid, who, name, at in events:
        payload[eid].add((who,name,dt.datetime.fromisoformat(at)))
    hits, starts = set(),set()
    for variants in payload.values():
        if len(variants)!=1:
            continue
        who,name,at=next(iter(variants))
        if who not in people or name not in ("course_open","lesson_start","lesson_complete","quiz_pass"):
            continue
        reg=people[who][2]
        if not reg<=at<=CUTOFF:
            continue
        if name=="lesson_start":
            starts.add(who)
        age=at-reg
        if dt.timedelta(days=7)<=age<dt.timedelta(days=14):
            hits.add(who)
    result=collections.defaultdict(lambda:[0,0,0,0])
    for who,(_,channel,reg) in people.items():
        if reg>CUTOFF:
            continue
        cohort=reg.date()-dt.timedelta(days=reg.weekday())
        counts=result[str(cohort),channel]
        mature=reg+dt.timedelta(days=14)<=CUTOFF
        for i,v in enumerate([1,who in starts,mature,mature and who in hits]):
            counts[i]+=v
    return [dict(zip("cohort_week channel enrolled activated observed retained".split(),(*k,*v))) for k,v in sorted(result.items())]


def edge_batch():
    # A at left bound, B at right bound, C one second before left bound,
    # D exact maturity at cutoff, E too young, F no events; X conflict held back.
    signup="2026-10-01T00:00:00"
    students=[(p,"Demo","Test",signup) for p in "ABCFX"]+[("D","Demo","Test","2026-10-18T23:59:59"),("E","Demo","Test","2026-10-19T00:00:00")]
    def ev(i,p,at,kind="course_open"):
        return (i,p,kind,at)
    left=ev("left","A","2026-10-08T00:00:00")
    events=[left,left,ev("right","B","2026-10-15T00:00:00"),
        ev("early","C","2026-10-07T23:59:59"),ev("mature","D","2026-10-25T23:59:59"),
        ev("young","E","2026-10-26T00:00:00"),ev("x","X","2026-10-10T00:00:00"),
        ev("x","X","2026-10-10T01:00:00"),ev("orphan","Q",signup),
        ev("before","A","2026-09-30T23:59:59"),ev("future","D","2026-11-02T00:00:00"),
        ev("bad","F",signup,"other")]
    return students,events


