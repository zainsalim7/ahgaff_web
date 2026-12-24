import json
from docx import Document
from openpyxl import Workbook
r=json.load(open('/app/memory/girls_schedule/read.json'))
doc=Document(); wb=Workbook(); wb.remove(wb.active); n=0
for s in r['sections']:
    np=max(c['p'] for row in s['rows'] for c in row['cells'])
    doc.add_paragraph(f"{s.get('department','')} — {s.get('level','')} {s.get('section','')} — {s.get('room','')}")
    t=doc.add_table(rows=1, cols=np+1); t.rows[0].cells[0].text="اليوم"
    ws=wb.create_sheet(f"{s.get('level','')} {s.get('section','')}".strip()[:30] or f"s{n}"); n+=1
    ws.append([f"{s.get('department','')} {s.get('room','')}"]); ws.append(["اليوم"]+[f"الفترة {i}" for i in range(1,np+1)])
    for i in range(1,np+1): t.rows[0].cells[i].text=f"الفترة {i}"
    for row in s['rows']:
        tr=t.add_row().cells; cr=t.add_row().cells; cr[0].text=row['day']
        xt=[""]*(np+1); xc=[row['day']]+[""]*np
        for c in row['cells']:
            tm=(c.get('time') or '').replace('-',' - ')
            tr[c['p']].text=tm; cr[c['p']].text=c['course']+("\n"+c['teacher'] if c.get('teacher') else "")
            xt[c['p']]=tm; xc[c['p']]=c['course']+("\n"+c['teacher'] if c.get('teacher') else "")
        ws.append(xt); ws.append(xc)
    doc.add_paragraph("")
doc.save('/tmp/sched.docx'); wb.save('/tmp/sched.xlsx')
print('ok', sum(len(x['cells']) for s in r['sections'] for x in s['rows']))
