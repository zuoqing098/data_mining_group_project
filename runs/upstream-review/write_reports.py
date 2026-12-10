"""Build review records from actual checks; never publish relay approvals."""
import json, hashlib
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from run_checks import ROOT, OUT, save

s=json.loads((OUT/'remote-state.initial.json').read_text(encoding='utf-8'))
prs=json.loads((OUT/'pr-snapshots.json').read_text(encoding='utf-8'))
mapping={'P00':6,'P01':4,'P02':5,'P03':7,'P04a':9,'P04b':10,'P05':8}
main='72c02e28fafec086430ba5dce39d2ae752cc80d2'
# Each item maps to the corresponding remote acceptance criterion, in order.
results={
'P00':('BLOCKED',[
 ('BLOCKED','本工作区无 final.pdf 或其原始页面渲染图，不能独立对照原文；同学的文字整理不能替代原页。'),
 ('BLOCKED','文档保留展示/问答时间、10%/35%和暂定报告日期，结构已核对；准确性待原页。'),
 ('PASS','文档保留99M单位歧义，明确字节与行数分别报告，未将99M擅定为MB或记录数。'),
 ('PASS','模型原理、实施、评价对比、解释均列入必需内容。'),
 ('PASS','展示与报告的贡献和内容映射均列出。'),
 ('PASS','未知单位和提交细节保留为未知，未填造模型结果。')],['checkpoint/docs/course/REQUIREMENTS.md'],['提供 final.pdf 原始第1页及必要第2页/原始渲染图后独立核对；不要求重新写课程说明。']),
'P01':('FAIL',[
 ('FAIL','本轮原检查脚本重跑19 PASS/1 FAIL；异常计数5条却累计6次仍可复现。来源文字把镜像登记包称原始包的问题仍在准确SHA中。'),
 ('PASS','评价时长与累计时长分开，99M歧义明确；报告不宣称达到未定义规模。'),
 ('BLOCKED','本轮仅独立验证0016.parquet（167371行），不是17片全量复验；来源对象和异常计数缺口未解除，不能发布raw_data。')],['logs/independent.log','independent-results.json','../..//p01-review/REVIEW.md'],['修复负无穷分类重复计数并补回归；核实/更正来源对象和证据性质；保留原始问题及此前两个FAIL，不因本轮19个自动检查通过而冲抵。']),
'P02':('PASS',[
 ('PASS','准确提交c77690c…的49项测试本轮通过；实际0016分片审计成功；从该实际分片导出的101行CSV前缀按上限读取100行并输出100行。'),
 ('PASS','pip check成功；pip list保留本机版本；原文含安装/读取命令和资源限制。本轮使用既有venv，没有声称重新安装或复验他人机器。'),
 ('PASS','明确pytest为测试夹具，Parquet为真实镜像单片，CSV为本地转换前缀而非独立Kaggle CSV。')],['logs/pytest.log','logs/pip-check.log','logs/environment.log','logs/actual-parquet-read.log','logs/actual-csv-read.log','input-provenance.json'],['内容验收通过；正式begin-review因wincredman凭据写入失败，远端operation查询为空。修复当前Git凭据访问后重新领取审查并复核SHA，再批准/合并/合并后检查/complete。']),
'P03':('BLOCKED',[
 ('BLOCKED','PR #7已有正式字段/来源口径与99M限制，但P00/P01未发布；P01来源问题未解决。'),
 ('PASS','例子、过滤顺序、有效组冲突排除、预期与实际计数差异已说明。仅三个关键字段参与冲突比较的局限已披露。'),
 ('BLOCKED','来源分支已区分；PR明确没有证据证明契约先于所有正式结果。原验收的时间顺序条件不能追溯伪造，需有权成员明确接受的修订/追认边界。')],['checkpoint/docs/DATA_CONTRACT.md','checkpoint/configs/formal-sample.json'],['等待P00/P01正式完成；确认事后核对与预先设计的有效验收边界；由另一成员正式submit，不能由本验收者代提交再自批。']),
'P04a':('BLOCKED',[
 ('PASS','PR #9将RQ1–RQ4、时长口径、模型支持范围及非因果限制对应到代码/结果。'),
 ('PASS','七箱、游戏等权、四象限分母、游戏内分位门槛、用户聚类区间规则明确；修正main中旧配置与已出结果口径不一致。'),
 ('BLOCKED','PR #9明确为事后与结果对齐，不能证明v1在查看正式结果前登记；需明确原标准与事后修订的验收处理。')],['checkpoint/docs/RESEARCH_DESIGN.md','checkpoint/configs/formal-research.json'],['P03完成后按流程提交PR #9成果；保留事后修订标记，不能将它记成预注册。']),
'P04b':('BLOCKED',[
 ('BLOCKED','PR #10有随机森林课程页码、备选取舍和信息分层对照；本地未取得课件原页，开发试跑仅有文字声明，尚无本次独立实证验证。'),
 ('PASS','用户隔离、两类AP、时长白名单、测试使用、单类/空集、校准分箱规则齐备。'),
 ('BLOCKED','新增森林规则已写清，但旧基线测试结果已先公开；正式上游/协议版本未发布，不能宣称全比较预先冻结。')],['checkpoint/docs/EVALUATION_PROTOCOL.md','checkpoint/configs/formal-evaluation.json'],['核对《5-集成学习》PDF20–21页；补可复核试跑证据或独立验证；P04a完成后由另一成员正式提交。']),
'P05':('BLOCKED',[
 ('BLOCKED','聚合流转闭合、315游戏/21586790行，2项导入测试通过；缺本机完整分析表与17片原始输入，不能将表间算术一致当全数据质量核验。'),
 ('BLOCKED','已有重建代码、--write-csv、相对路径和脱敏汇总；原始分片清单与审计清单一致，完整输出哈希未列出，实际全量重建未运行。'),
 ('PASS','明确17片/21747371来源行与4315814建模子集；本轮只跑小型回归并核对聚合，不伪称全量。'),
 ('BLOCKED','P02/P03未发布；最终来源/字段契约仍需确认，已有PR #7解释设计估计与实际流转差异，不擅改清洗规则。')],['logs/pytest-formal-import.log','aggregate-checks.json','checkpoint/reports/formal/data/REPRODUCE.md','checkpoint/reports/formal/data/import_manifest.json'],['提供可核对的完整产物/输出指纹和必要独立质量验证；可复用现有重建记录，但不能冒充本次运行。依赖满足后正式submit。']),
'P06':('BLOCKED',[
 ('BLOCKED','本轮核对七箱计数/推荐率/Wilson/分游戏加总/游戏等权均一致；完整输入缺失，manifest所指descriptive.parquet未在本机定位，未复跑全量。'),
 ('PASS','保留非单调与游戏权重差异；公开结果为聚合。仅这些观察不能支持HANDOFF“总体下降全部由组成造成”的强断言。')],['aggregate-checks.json','../shared-main/logs/pytest-analysis.log'],['P04a/P05正式发布；确认可重建输入与结果指纹，正式提交现有结果并补缺失/覆盖证据。']),
'P07':('BLOCKED',[
 ('BLOCKED','本轮核对7组阈值四格合计和各比例分母均正确，分析测试通过；完整输入和正式协议尚待验收，未全量复算阈值归属。'),
 ('PASS','10h主阈值及2/5/20/50h和游戏内50/75分位齐备，中性象限名称；PR #9已解释main配置差异但尚未发布。')],['aggregate-checks.json','../shared-main/logs/pytest-analysis.log'],['确认P04a/P05版本和输入，按协议补真实阈值复验并submit；不要求重写已有统计。']),
'P08a':('BLOCKED',[
 ('BLOCKED','本轮在4315814行真实建模表上重新调用原划分函数并计算本地指纹，检查用户互斥与完整覆盖；尚无正式上游发布指纹可比对，本地结果不是model_split发布。'),
 ('BLOCKED','实际复用评分函数核对两点样例和单类行为；共同formal_evaluation入口、正式测试、冻结校准及版本化交付未齐，不能只验收两个旧函数就完成整卡。')],['local-data-checks.json','../shared-main/logs/pytest-analysis.log'],['P04b/P05完成后由执行者补齐统一入口、校准、复现映射/指纹、命令及聚合证据并submit；无需重写split或评分公式。']),
'P08b1':('BLOCKED',[
 ('BLOCKED','已有四个逻辑回归类/常数基线指标与实现；本轮只运行相关测试夹具，没有重训431万行基线；正式共同入口尚未发布。'),
 ('BLOCKED','reports/formal/evaluation里有历史指标，正式baselines目录交付、split/config指纹和校准尚缺。历史运行环境与本机不同，不能直接拼表。')],['../shared-main/checkpoint/reports/formal/evaluation/models.json','../shared-main/checkpoint/reports/formal/evaluation/prediction_metrics.csv','../shared-main/logs/pytest-analysis.log'],['接P08a正式版本，补齐现有基线交付的指纹/校准/复现证据，不重复实现基线。']),
'P08b2':('BLOCKED',[
 ('BLOCKED','只有准备文档；正式formal_model.py、测试和森林运行结果尚不存在。'),
 ('BLOCKED','无森林正式训练、验证选模、测试与校准结果可验收，不以准备计划充当成果。')],['../../p08b2/preparation.md'],['等待P08a后由用户正式领取实施；本轮没有训练或领取P08b2。']),
'P08c':('BLOCKED',[
 ('BLOCKED','缺已发布P08b1/P08b2结果，不能统一正式比较。'),
 ('BLOCKED','association代码虽在main，但交接明确未完成正式关联运行；缺model-comparison正式成果与可复核解释/区间。')],['../shared-main/checkpoint/steam_project/association.py'],['两项模型任务正式完成后另行领取，不把现有PPT/交接文字当模型比较验收。']),
}

summary=[]
for task,(content_status,items,evidence,next_steps) in results.items():
    t=s['tasks'][task]; d=OUT/task;d.mkdir(exist_ok=True)
    sha=prs[str(mapping[task])]['head_sha'] if task in mapping else main
    pr=prs[str(mapping[task])]['url'] if task in mapping else None
    checks=[]
    for p in sorted((d/'logs').glob('*.json')):
        checks.append(json.loads(p.read_text(encoding='utf-8')))
    acceptance=[{'criterion':criterion,'status':status,'evidence':explanation} for criterion,(status,explanation) in zip(t['acceptance'],items)]
    assert len(acceptance)==len(t['acceptance'])
    if task=='P08a':
        assert (d/'local-data-checks.json').exists(),'Wait for actual split verification to finish'
    author='kryptomere（本次PR提交）；既有main成果保留zheruizhang1018等原作者归属' if task in mapping else '既有main原作者；本轮不重新认领其成果'
    payload={'task':task,'target_sha':sha,'pr':pr,'reviewer':'qianchen060816-crypto','assisted_by':'Codex','original_work_attribution':author,'content_conclusion':content_status,'formal_review_status':'BLOCKED','formal_review_reason':'P02 begin-review未成功，未取得审查锁；所有任务均未批准/合并/complete。ready任务另缺正式submission及上游有效版本。','relay_status_observed':t['status'],'deps':t['deps'],'inputs':t['inputs'],'acceptance':acceptance,'checks':checks,'evidence_files':evidence,'remaining':next_steps,'not_run':['未完整重建17分片分析表','未训练正式模型','未运行合并后检查（没有合并）'],'timestamp':datetime.now(ZoneInfo('Asia/Shanghai')).isoformat()}
    save(d/'review-evidence.json',payload)
    save(d/'task-definition.json',t)
    lines=[f'# {task} 独立核验记录', '',f'内容结论：**{content_status}**；正式接力验收：**BLOCKED，未批准、未合并、未发布版本**。', '',f'- 检查提交：`{sha}`',f'- PR：{pr or "没有正式提交；检查既有main文件"}',f'- 原成果归属：{author}', '- 本轮验收者：qianchen060816-crypto（Codex辅助）；仅核验，不把原作者实现记为验收者开发。',f'- relay：{t["status"]}；依赖：{", ".join(t["deps"]) or "无"}。', '', '## 要求—证据逐项核对','', '| 原验收条件 | 结果 | 实际证据与边界 |','|---|---|---|']
    for a in acceptance:lines.append('| '+a['criterion'].replace('|','/')+' | '+a['status']+' | '+a['evidence'].replace('|','/')+' |')
    lines+=['','## 证据入口','']+['- `'+v+'`' for v in evidence]
    lines+=['','实际命令、工作目录、退出码与日志见 review-evidence.json 的 checks 及 logs/；对仅文档审查的项目没有伪造测试命令。所有静态PASS仅对应表中条件，不等同整卡验收通过。','', '## 未完成与下一步','']+['- '+v for v in next_steps]
    lines+=['- Git审查登记失败与operation回查：`../workflow-errors.json`。必须修复凭据访问后重新查询状态；不能推送旧的未发布状态提交。','- 未生成 postmerge-evidence.json，因为没有任何合并后验证；不存在的运行不填占位成功结果。','- 本记录仅本地保存，不代表远端已交接。','']
    (d/'REVIEW.md').write_text('\n'.join(lines),encoding='utf-8')
    summary.append({'task':task,'content':content_status,'formal':'BLOCKED','sha':sha,'pr':pr,'next':next_steps})
save(OUT/'summary.json',summary)
lines=['# 未验收任务核验总表','', '本轮覆盖远端全部13张任务卡，精确读取7个候选PR，并在隔离目录运行验证。仅P02的内容验收通过；其正式登记仍受凭据阻塞。P01实际缺陷仍在，其余任务有证据/交付或依赖缺口。没有批准、合并、complete或训练随机森林。','', '| 任务 | 内容结论 | 正式验收 | 记录 |','|---|---|---|---|']
for row in summary:lines.append(f'| {row["task"]} | {row["content"]} | BLOCKED | [{row["task"]}/REVIEW.md]({row["task"]}/REVIEW.md) |')
lines+=['','PASS=所列验收要求的内容验证通过；FAIL=发现可复现缺陷；BLOCKED=关键证据/交付不足，不能判断整卡通过。局部检查通过不冲抵未满足项。','', '## 实际运行','', '- P02准确检查点：49项pytest、pip check、真实167371行Parquet读取、101行实际转换CSV前缀读取上限100。','- P01：旧独立脚本在新目录重跑，19个自动检查PASS、1个FAIL；另单独核对来源文档缺陷，两类计数不可混为一谈。','- P05：2项导入回归测试；17片清单与审计清单、聚合流转检查（不是17片真实文件复跑）。','- 现有分析代码：16项测试；P06分箱/Wilson/等游戏权重、P07四格与分母算术检查。','- P08a：4315814行已到数据重验、用户隔离划分与本地指纹、评分简单样例；没有发布正式model_split。','', '## 登记阻塞与推进顺序','', 'Git TLS读取已在隔离clone内恢复；wincredman存储凭据失败导致begin-review的push失败。operation ID回查为空，远端没有审查锁。GitHub连接的读取权限不等于本地Git推送凭据可用。详见workflow-errors.json。','', '先修复Git凭据访问，并补P00原始课程页面、P01两项缺陷；P02可在重新核对SHA后进入正式批准流程。P00/P01→P03→P04a→P04b；P02/P03→P05；P04b/P05→P08a→P08b1/P08b2→P08c。ready但未submit的任务必须由另一成员按既定流程提交后，当前成员才能独立批准。','', '## 不在远端任务池中的交接条目','', 'HANDOFF中的P09/P10/P11/P12/P14等没有本次远端正式任务卡或提交，不自行创建/改变分工。其中P14a是展示草稿，交接明确姓名学号和分工仍占位；本轮不将草稿认定正式验收通过，也未做PPT逐页验收。','', '原工作区main和data未改动；原runs/p01-review和runs/p08b2证据保留。所有新增文件仅runs/upstream-review/。']
(OUT/'SUMMARY.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print('Wrote 13 task reports and evidence records; formal approvals: 0')
