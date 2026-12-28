"""安伴：单机、单用户演示。仅使用 Python 标准库。"""
import json, sqlite3, re, webbrowser, os
from datetime import datetime, date, timedelta
from pathlib import Path
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = Path(__file__).resolve().parent
DB = os.environ.get("ANBAN_DB", str(ROOT / "anban.db"))
HOSP = ["安和医院","江城医院","武汉协和医院"]
DEPT = ["心内科","眼科","骨科","内分泌科"]
TIMES = ["09:00","10:30","14:30","16:00"]
OPTIONS = dict(h=HOSP,d=DEPT,alt=["可以","不换日期"],care=["需要陪同","不用陪同"],
               ride=["公交","打车"],alarm=["需要提醒","不用提醒"],to=["女儿","儿子","不通知"],time=TIMES)
QUEST = dict(h="您想去哪家医院？",d="您要复诊哪个科室？",day="您想哪天去？",alt="没号时，可以推荐其他日期吗？",
             time="您想选哪个时间？",care="需要家人陪同吗？",ride="从春晖小区出发，怎么去？",alarm="需要复诊和出发提醒吗？",to="要把安排发给谁？")
def today():
    return date.today()

def parse(t):
    if re.search("呼吸困难|喘不过气|胸痛|昏迷|大出血|意识不清|急救|胸口剧痛",t):
        return dict(stop="请立即联系当地急救服务或请身边人帮忙。已停止本次办理。")
    if re.search("剂量|吃.*药|诊断|解读|加药|停药|治疗|什么病|用药|减药|药量|化验单|检查结果",t):
        return dict(stop="这里只能安排复诊。诊断、检查解读和用药请咨询医生。")
    p={}
    for k,arr in OPTIONS.items():
        for v in arr:
            if v in t:
                p[k]=v
                break
    if '换日期' in t and '不换日期' not in t:p['alt']='可以'
    if '协和' in t:p['h']=HOSP[-1]
    if '心血管' in t:p['d']=DEPT[0]
    if re.search('不(?:可以|能|想|要|愿意|允许|方便)?换(?:个)?日(?:期|子)|不要换|不接受其他日期|不能改期',t):
        p['alt']='不换日期'
    # 各项偏好独立解析，避免把“不需要陪同”理解为需要。
    neg = r'(?:不(?:用|要|需要|想|必)?|别|无需|取消)'
    if '提醒' in t:
        off = re.search(neg + r'(?:再|给我|设置|出发|复诊|日程|的)*提醒', t)
        p['alarm'] = '不用提醒' if off else '需要提醒'
    if '陪' in t:
        alone = re.search(neg + r'(?:让|请|家人|家属|女儿|儿子|人|来)*陪', t)
        p['care'] = '不用陪同' if alone else '需要陪同'
    # 陪同者和接收者分别取值。未指定或有多个对象时清空旧选择。
    p.pop('to',None)
    if t.strip() in ['女儿','儿子']:
        p['to']=t.strip()
    for clause in re.split(r'[，,。！；;]|但是|但|然后|改为',t):
        action=re.search(r'通知|告诉|发消息|联系',clause)
        if not action:
            continue
        before=clause[:action.start()]
        if re.search(neg + r'(?:再|帮我|帮忙|去|给|向|和|让|我|的|女儿|儿子|家人|家属)*$',before):
            p['to']='不通知'
            continue
        after=clause[action.end():]
        target=before.split('给')[-1] if action[0]=='发消息' else after
        people=set(re.findall('女儿|儿子',target))
        p['to']=people.pop() if len(people)==1 else ''
    if '医院' in t and 'h' not in p:
        p['h'] = ''
    for i,w in enumerate(['今天','明天','后天']):
        if w in t:p['day']=str(today()+timedelta(days=i))
    m=re.search(r'(下|本|这)?(?:周|星期)([一二三四五六日天])',t)
    if m:
        delta='一二三四五六日天'.index(m[2])%7-today().weekday()
        p['day']=str(today()+timedelta(days=delta+7 if m[1]=='下' else delta%7))
    m=re.search(r'\d{4}-\d\d-\d\d',t)
    if m:p['day']=m[0]
    return dict(fields=p,visit=bool(p or re.search("复诊|复查|再去看看|挂号|预约",t)))

def slots(day):
    return [] if day.weekday()==6 else TIMES

def travel(p):
    minutes=[35,50,45][HOSP.index(p['h'])]-(15 if p['ride']=='打车' else 0)
    at=datetime.fromisoformat(p['day']+' '+p['time'])
    leave=at-timedelta(minutes=minutes+20)
    return leave.strftime('%H:%M'),[(at-timedelta(hours=1)).strftime('%H:%M'),(leave-timedelta(minutes=15)).strftime('%H:%M')]

def run(a):
    with closing(sqlite3.connect(DB)) as c, c:
        c.execute('CREATE TABLE IF NOT EXISTS visits(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
        c.execute('BEGIN IMMEDIATE')
        rows=[json.loads(x[0]) for x in c.execute('SELECT payload FROM visits ORDER BY id DESC')]
        op=a.get('op')
        if op=='home':return dict(rows=rows,options=OPTIONS,questions=QUEST,today=str(today()))
        if op=='parse':return parse(a['text'])
        p=a.get('p',{})
        old=next((r for r in rows if r['id']==p.get('id')),None)
        if 'id' in p and (not old or old['rev']!=p.get('rev') or old['cancel']):
            return dict(error="记录有变，请返回我的预约重新查看。")
        if op=='cancel':
            if not old or a.get('confirm') is not True:return dict(error="请先确认取消。")
            old.update(cancel=True,rev=old['rev']+1,alerts=[],msg="已取消" if old['msg'] else "")
            c.execute('UPDATE visits SET payload=? WHERE id=?',(json.dumps(old),old['id']))
            return old
        if a.get('fail'):return dict(error="号源查询暂时失败。请重试，已填写的信息会保留。")
        for k,q in QUEST.items():
            if k=='day':
                try:day=date.fromisoformat(p[k])
                except (KeyError,TypeError,ValueError):return dict(ask=k,q=q)
                if str(day)!=p[k]:return dict(ask=k,q=q)
                if day<today():return dict(ask=k,q="日期已过，请重新选择。")
            elif k=='time':
                if not slots(day):
                    return dict(ask="day",q="周日没有号。请选择其他日期。",choices=[str(day+timedelta(days=n)) for n in (1,2)] if p['alt']=='可以' else [])
                busy={r['time'] for r in rows if r['day']==p['day'] and not r['cancel'] and r!=old}
                busy.add("10:30")
                if day==today():busy.update(x for x in TIMES if x<=datetime.now().strftime('%H:%M'))
                free=[x for x in TIMES if x not in busy]
                if not free:return dict(ask='day',q='当天没有剩余时段，请另选日期。')
                if p.get(k) not in free:return dict(ask=k,q="时间冲突或已过，请换个时间。" if p.get(k) else q,choices=free)
            elif p.get(k) not in OPTIONS[k]:return dict(ask=k,q=q)
        r={k:p[k] for k in QUEST}
        leave,alerts=travel(p)
        r.update(leave=leave,alerts=alerts if p['alarm']=='需要提醒' else [],
                 papers='身份证、医保卡、病历、'+['既往心电图','验光记录','既往影像','既往检验单'][DEPT.index(p['d'])],
                 msg='' if p['to']=='不通知' else f"{p['to']} · {p['day']} {p['time']} {p['h']}{p['d']}，{p['care']}")
        if op=='preview':return dict(plan=r)
        if op!='save' or a.get('confirm') is not True or a.get('plan')!=r:return dict(error="计划未确认或已变化，请重新核对。")
        key=old['id'] if old else c.execute("INSERT INTO visits(payload) VALUES ('')").lastrowid
        r.update(id=key,rev=old['rev']+1 if old else 1,cancel=False)
        c.execute("UPDATE visits SET payload=? WHERE id=?",(json.dumps(r),key))
        return r

class Handler(BaseHTTPRequestHandler):
    def send(self,b,m):
        self.send_response(200)
        self.send_header('Content-Type',m+'; charset=utf-8')
        self.send_header('Content-Length',str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    def do_GET(self):
        if self.path!='/':return self.send_error(404)
        self.send((ROOT/'index.html').read_bytes(),'text/html')
    def do_POST(self):
        if self.path!='/api' or self.headers.get('Content-Type')!='application/json' or self.headers.get('Origin','http://'+self.headers['Host'])!='http://'+self.headers['Host']:return self.send_error(403)
        try:
            n=int(self.headers['Content-Length'])
            if not 0<n<16384:raise ValueError
            out=run(json.loads(self.rfile.read(n)))
        except (ValueError,TypeError,AttributeError,KeyError,sqlite3.Error):
            out={'error':'请求失败，请检查输入后重试。'}
        self.send(json.dumps(out).encode(),'application/json')

if __name__=='__main__':
    server=HTTPServer(('127.0.0.1',8765),Handler)
    print("http://127.0.0.1:8765")
    if not os.getenv("ANBAN_DB"):webbrowser.open('http://127.0.0.1:8765')
    server.serve_forever()
