"""Portable dashboard export: no hosted scripts, no real learner-level data."""
import json


def render(summary):
    data=json.dumps(summary["cohorts"],ensure_ascii=False).replace("<","\\u003c")
    return """<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>StudyPulse · недельные когорты</title><style>
*{box-sizing:border-box}body{margin:0 auto;padding:32px 18px;max-width:900px;font:16px/1.5 system-ui;background:#f6f7f5;color:#182921}h1{font-size:clamp(26px,5vw,47px);line-height:1.04;margin:16px 0}.eyebrow{letter-spacing:.11em;font-size:12px;text-transform:uppercase;color:#46664c}section{margin:26px 0}label{font-weight:600}select{padding:7px;max-width:100%;margin-left:.5em}strong{font-variant-numeric:tabular-nums}#score{font-size:32px;color:#186240}table{border-collapse:collapse;width:100%;background:#fff;font-size:14px}th,td{text-align:right;padding:8px;border-bottom:1px solid #d6dfd7}th:first-child,td:first-child{text-align:left}.scroll{overflow:auto}footer{color:#405144}button:focus,select:focus{outline:2px solid #116535}</style>
<main><span class="eyebrow">StudyPulse / синтетические данные</span><h1>Возвращаются ли студенты через неделю?</h1><p>Доля зарегистрированных студентов с хотя бы одним событием после семи полных суток с регистрации, но до истечения четырнадцати. В знаменателе только те, кого наблюдали полные 14 суток. Срез на 1 ноября 2026 года, 23:59:59.</p>
<label>Канал<select id="channel"><option value="">Все каналы</option></select></label>
<section aria-live="polite"><strong id="score"></strong><p id="detail"></p></section>
<div class="scroll"><table><thead><tr><th>Неделя регистрации</th><th>Регистрации</th><th>Наблюдались 14 дней</th><th>Вернулись</th><th>Доля</th></tr></thead><tbody id="grid"></tbody></table></div>
<footer><p>Процент рассчитан по сумме числителя и знаменателя, а не как среднее процентов строк. «—» означает отсутствие зрелой когорты. Это демонстрационные данные; различия не доказывают влияние канала.</p></footer></main>
<script>const rows=DATA;const sel=document.getElementById('channel'),grid=document.getElementById('grid'),score=document.getElementById('score'),detail=document.getElementById('detail');const fmt=(n,d)=>d?(100*n/d).toLocaleString('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2})+'%':'—';for(const channel of [...new Set(rows.map(r=>r.channel))].sort()){sel.add(new Option(channel,channel))}
function show(){let a=0,b=0,c=0;let by=new Map();for(let r of rows.filter(r=>!sel.value||r.channel===sel.value)){a+=r.enrolled;b+=r.observed;c+=r.retained;let k=r.cohort_week,v=by.get(k)||[0,0,0];v[0]+=r.enrolled;v[1]+=r.observed;v[2]+=r.retained;by.set(k,v)}score.textContent=fmt(c,b);detail.textContent=c+' вернулись из '+b+' с полным окном. Еще '+(a-b)+' не вошли в знаменатель.';grid.replaceChildren();for(let [k,v] of by){let tr=grid.insertRow();for(let s of [k,...v,fmt(v[2],v[1])])tr.insertCell().textContent=s}}sel.addEventListener('change',show);show();</script></html>""".replace("DATA",data)
