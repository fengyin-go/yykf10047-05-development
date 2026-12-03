# 实验记录协作台

实验室人员协同管理实验方案、试剂配制批次和观测记录，按项目归属核对实验结论。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 实验项目 | `project` | 实验项目 | 项目名称、立项日期、研究目标 |
| 实验方案 | `protocol` | 实验方案 | 方案编号、方案版本、适用范围 |
| 试剂配制 | `reagent` | 试剂配制 | 试剂名称、配制日期、批次编号 |
| 样本登记 | `sample` | 样本 | 样本编号、样本类型、采集日期 |
| 观测记录 | `observation` | 观测记录 | 观测时间、观测指标、测量数值 |
| 仪器校准 | `instrument` | 仪器校准 | 仪器名称、校准日期、校准结果 |
| 实验结论 | `conclusion` | 实验结论 | 结论编号、关联方案、结论摘要 |
| 偏差记录 | `deviation` | 偏差记录 | 偏差描述、发现时间、影响评估 |
| 温控日志 | `temperature` | 温控日志 | 记录时间、设定温度、实际温度 |
| 耗材领用 | `consumable` | 耗材领用 | 耗材名称、领用数量、领用日期 |
| 标本制作 | `specimen` | 标本制作 | 标本编号、来源样本、制作方法 |
| 培养监测 | `culture` | 培养监测 | 培养基批号、接种日期、生长状态 |
| 灭菌记录 | `sterilization` | 灭菌记录 | 灭菌方法、灭菌温度、持续时间 |
| 溶液标定 | `solution` | 溶液标定 | 溶液名称、标定日期、标定浓度、浓度单位 |
| 标定采用凭证 | `adoption` | 标定采用凭证 | 凭证编号、验证记录、标定记录、原始浓度/单位、基准浓度 |
| 检测方法 | `method` | 检测方法 | 方法编号、方法来源、适用范围 |
| 方法验证 | `validation` | 方法验证 | 验证方法、验证参数、实测浓度(mg/L)、回收率值 |
| 废液处理 | `waste` | 废液处理 | 废液类型、产生日期、处理方式 |
| 安全巡检 | `safety` | 安全巡检 | 巡检日期、巡检区域、隐患描述 |
| 标准物质 | `reference` | 标准物质 | 物质名称、证书编号、定值日期 |
| 同行评审 | `review` | 同行评审 | 评审编号、评审意见、评审日期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 标定采用与方法验证的浓度核对口径

- 浓度单位口径在 `backend/app/units.py`：本批支持 `ng/L、μg/L、mg/L、g/L、mg/mL、g/mL`，
  统一换算到基准口径 **mg/L**；表外单位一律视为不明确，不做猜测换算。
- 溶液标定在「标定确认」时校验数值可解析、单位在本批范围内；确认后记录冻结
  （`frozen`）。单位更正走 `POST /api/solution/{id}/correction`：原记录只追加
  更正留痕（原值、原单位不动），另建一笔关联的新版本记录，杜绝原值与新单位混用。
- 方法验证先通过 `POST /api/validation/{id}/references` 领取已确认标定记录作为参考项；
  「验证确认」时逐条核对来源，任一参考项单位不明或来源不清即整批驳回，问题参考项
  保留在记录上并按本批范围注明不合格原因（见 `GET .../references`）。
- 全部合格时由 `app/services/adoption.py` 生成**标定采用凭证**（`adoption` 模块，只读、
  不可手工登记），快照原值、原单位与 mg/L 基准换算值，并把计算快照冻结进验证记录；
  采用结果同步到方法验证台账。重复提交在事务内二次校验，只有一份计算结果生效。
- 已签发结论可随时通过 `POST /api/validation/{id}/recompute` 凭原凭证按原单位复算回收率；
  标定之后的单位更正不影响已签发结论。
- 等价换算示例：`1 g/L` 与 `1000 mg/L` 在 mg/L 口径下基准浓度相同，回收率结果一致。
