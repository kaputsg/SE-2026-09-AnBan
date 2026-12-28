"""独立临时数据库，检查业务规则；python verify.py。"""
import tempfile,sys,platform,os,json
from time import perf_counter
from datetime import timedelta
from pathlib import Path
import app
sys.stdout.reconfigure(encoding='utf-8')
tmp=tempfile.TemporaryDirectory()
app.DB=str(Path(tmp.name)/'test.db')
day=app.today()+timedelta(days=7-app.today().weekday())
p=dict(h="安和医院",d="心内科",day=str(day),time="14:30",alt="可以",care="需要陪同",ride="公交",alarm="需要提醒",to="女儿")
def preview(**fields):return app.run(dict(op="preview",p=p|fields))
def save(x,yes=True):return app.run(dict(op="save",p=x,confirm=yes,plan=app.run(dict(op="preview",p=x)).get('plan')))
def rows():return app.run(dict(op="home"))['rows']
cases=[]
def test(fr,action,expected,actual,n=False):
    ident=('NFT' if n else 'TC')+'-%02d'%(1+sum(r[0].startswith('NFT' if n else 'TC') for r in cases))
    rec=[ident,('NFR' if n else 'FR')+'-%02d'%fr,action,str(expected),str(actual),'通过' if expected==actual else '未通过']
    cases.append(rec)
    print(' | '.join(rec))
print(app.today(),platform.system(),sys.version.split()[0],app.sqlite3.sqlite_version,day)
test(1,'输入“下周三协和心血管复查”','武汉协和医院心内科'+str(day+timedelta(days=2)),''.join(app.parse('下周三协和心血管复查')['fields'][i] for i in ['h','d','day']))
test(1,'输入“天气如何”',False,app.parse('天气如何')['visit'])
test(2,'只给医院，查看追问','d',app.run(dict(op='preview',p={'h':p['h']}))['ask'])
test(2,'输入不存在的医院','h',preview(h='未知医院')['ask'])
test(3,'下周一查号，暂不选时间','09:00 14:30 16:00',' '.join(preview(time='')['choices']))
test(3,'改到周日，接受换日，统计备选数',2,len(preview(day=str(day+timedelta(days=6)))['choices']))
test(4,'预览后查看预约总数',0,len(rows()))
test(4,'给出非法日期 2030-02-30','day',preview(day='2030-02-30')['ask'])
test(5,'心内科查材料','身份证、医保卡、病历、既往心电图',preview()['plan']['papers'])
test(5,'未知科室不得返回材料',False,'plan' in preview(d='未知科'))
test(6,'14:30 检查冲突',True,'plan' in preview())
test(6,'10:30 已有固定日程','time',preview(time='10:30')['ask'])
test(7,'安和医院公交，14:30 就诊','13:35',preview()['plan']['leave'])
test(7,'选未支持的交通方式','ride',preview(ride='飞机')['ask'])
test(8,'启用复诊和出发提醒',['13:30','13:20'],preview()['plan']['alerts'])
test(8,'关闭提醒',[],preview(alarm='不用提醒')['plan']['alerts'])
test(9,'查看消息草稿接收者','女儿',preview()['plan']['msg'][:2])
test(9,'不通知时消息为空',0,len(preview(to='不通知')['plan']['msg']))
test(10,'未确认提交，查看错误','计划未确认或已变化，请重新核对。',save(p,False)['error'])
r=save(p)
test(10,'确认预约，检查通知、提醒、预约数',[True,2,1],[bool(r['msg']),len(r['alerts']),len(rows())])
test(11,'注入查询故障',True,'重试' in app.run(dict(op='preview',p=p,fail=True))['error'])
test(11,'改医院后重试 16:00 打车','15:05',preview(h='江城医院',time='16:00',ride='打车')['plan']['leave'])
test(12,'普通复诊请求能继续',True,app.parse('医生叫我再去看看')['visit'])
test(12,'要求解读检查结果','医生',app.parse('解读检查结果')['stop'][-3:-1])
test(12,'紧急描述同时请求预约',True,'急救' in app.parse('呼吸困难想预约')['stop'])
test(6,'重复预约同一时段','time',preview()['ask'])
r2=save(r|dict(time='16:00'))
test(3,'确认改为16:00，读取版本号',2,r2['rev'])
test(10,'用旧版本申请取消',True,'error' in app.run(dict(op='cancel',p=r,confirm=True)))
test(10,'未确认取消',False,('error' not in app.run(dict(op='cancel',p=r2))))
test(3,'确认取消后读取提醒',[],app.run(dict(op='cancel',p=r2,confirm=True))['alerts'])
denied=app.parse('不用家人陪同，不要告诉女儿，不需要出发提醒')['fields']
draft=preview(**denied)['plan']
test(9,'明确不要告诉女儿，检查消息长度',0,len(draft['msg']))
test(8,'不需要出发提醒，检查提醒条数',0,len(draft['alerts']))
test(1,'不用家人陪同，核对陪同选项','不用陪同',draft['care'])
test(9,'只提到女儿陪同，检查是否预选通知对象',False,'to' in app.parse('我女儿来陪我')['fields'])
test(2,'已有医院后要求换到未知医院，重新询问','h',preview(**app.parse('换到其他医院')['fields'])['ask'])
test(9,'单独关闭陪同，保留明确通知','女儿',app.parse('不需要家人陪同，但请通知女儿')['fields']['to'])
def parsed_plan(text):
    return p | app.parse(text)['fields']
quiet=save(parsed_plan('不需要给女儿发消息'))
test(9,'不需要给女儿发消息，保存后查收件箱',0,len(rows()[0]['msg']))
app.run(dict(op='cancel',p=quiet,confirm=True))
son=save(parsed_plan('不要女儿陪同，通知儿子'))
test(9,'不要女儿陪同，通知儿子，读取已存消息','儿子/不用陪同',rows()[0]['msg'][:2]+'/'+rows()[0]['care'])
app.run(dict(op='cancel',p=son,confirm=True))
fixed=app.parse('明天去江城医院，不可以换日期')['fields']
fixed['day']=str(day+timedelta(days=6))
test(3,'不可以换日期，模拟周日无号，检查备选数',0,len(preview(**fixed)['choices']))
ms=[]
for i in range(10):
    t=perf_counter();preview(time='');ms.append(round((perf_counter()-t)*1000,3))
print('ms',ms)
test(1,'10次本地查号每次不超过2000ms',True,max(ms)<=2000,True)
test(2,'无确认连续提交5次，新增数',0,sum('id' in save(p,False) for _ in range(5)),True)
test(3,'故障后原参数重试可生成计划',True,'plan' in preview(),True)
test(4,'新连接读取已取消记录',True,rows()[0]['cancel'],True)
test(5,'缺少全部信息时只返回一个问题',1,app.run(dict(op='preview',p={}))['q'].count('？'),True)
tmp.cleanup()
assert all(x[-1]=='通过' for x in cases)
