# 地质灾害隐患点管理系统

地质工程师、监测员和应急指挥员共同管理地质灾害隐患点巡查监测，记录变形数据和触发因素，核验预警等级后启动应急响应方案。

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
| 隐患点登记 | `hazard_point` | 隐患点 | 隐患点编号、灾害类型、地理位置 |
| 监测设备 | `monitor_device` | 仪器档案 | 设备编号、设备类型、安装位置 |
| 位移监测 | `displacement_data` | 位移数据 | 关联设备、水平位移、垂直位移 |
| 降雨记录 | `rainfall_record` | 降雨数据 | 监测站点、小时雨量、日累计雨量 |
| 巡查路线 | `patrol_route` | 巡查方案 | 路线名称、途经隐患点、巡查周期 |
| 现场检查 | `site_inspect` | 检查记录 | 检查隐患点、检查项目、检查结果 |
| 应急方案 | `emergency_plan` | 应急预案 | 方案名称、适用灾种、响应级别 |
| 疏散演练 | `evacuation_drill` | 演练记录 | 演练方案、演练区域、参与人数 |
| 预警发布 | `early_warning` | 预警信息 | 预警编号、隐患点、预警等级 |
| 避让搬迁 | `relocate_record` | 搬迁档案 | 隐患点、受威胁户数、受威胁人数 |
| 地质调查 | `geology_survey` | 调查报告 | 调查区域、地层岩性、构造特征 |
| 专家评审 | `expert_review` | 评审意见 | 评审项目、评审专家、评审意见 |
| 工程治理 | `engineering_treat` | 治理工程 | 关联隐患点、工程类型、承建单位 |
| 资金拨付 | `fund_allocate` | 资金台账 | 项目名称、资金来源、申请金额 |
| 无人机巡查 | `drone_survey` | 航拍任务 | 任务区域、飞行路线、拍摄分辨率 |
| 卫星InSAR | `satellite_insar` | 形变分析 | 分析区域、数据源、形变速率 |
| 科普宣传 | `public_education` | 宣传活动 | 活动主题、宣传形式、受众群体 |
| 值班安排 | `duty_schedule` | 值班记录 | 值班人员、值班时段、值班区域 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 搬迁完成恢复 × 隐患点保护交割（MV-632 场景）

`避让搬迁` 与 `隐患点登记` 围绕同一批家庭单和同一笔《隐患点保护交割凭单》联动：

- 种子批次 `MV-632`（搬迁档案 id=4，关联隐患点 `HP-25006`）含两张家庭单：
  `HH-331` 已到并持有原回执 `AS-RCPT-331`（2026-12-03 16:42，阳光安置点）；
  `HH-332` 仍在途中，无签收与真实安置去向。
- 搬迁页对 MV-632 发起 `完成确认`（通用动作 `POST /api/relocate_record/4/actions {"action":"完成确认"}`
  或专用 `POST /api/relocate_record/4/completion/confirm`）：只把已真实签收的家庭纳入确认范围，
  生成确认 `QR-MV-632-01` 与凭单 `JG-MV-632-01`。
- 确认按批次幂等：回包断开后回到工作台点“继续恢复确认”（`/completion/resume`，可复用同一
  `request_id`），重复请求只认回先前一份确认的编号、结果与原确认时间，不重复生成确认/凭单。
- 隐患点工作台用凭单办理 `保护交割`（`POST /api/hazard_point/6/handover` 或通用动作
  `{"action":"保护交割"}`）：同一事务内更新凭单、隐患点`保护对象`和搬迁确认的交割状态；
  只解除凭单`登记范围`内且有真实安置去向/回执的 `HH-331`，`HH-332` 继续`在册保护`并写明在途原因。
- 凭单`登记范围`（住户、签收时间、安置地点）出具即冻结；后续 `HH-332` 补到
  （`POST /api/relocate_record/4/families/HH-332/sign`）只更新家庭单并另开
  `QR-MV-632-02` / `JG-MV-632-02`，原凭单登记内容不变；第二笔交割为累计投影，不会把
  已由第一笔凭单解除的家庭改回在册。
- 凭单清单：`GET /api/protection-vouchers?batch=MV-632`；保护责任总览：
  `GET /api/hazard-points/protection-overview`；搬迁恢复视图：
  `GET /api/relocate_record/4/completion`。
- 前端在 `WorkbenchView` 中对 `relocate_record` / `hazard_point` 分别挂载
  `RelocationWorkflowPanel.vue` 与 `HazardHandoverPanel.vue`，带 `mv632-confirm`、
  `mv632-resume`、`handover-JG-MV-632-01`、`protection-object-HH-332` 等测试锚点。
