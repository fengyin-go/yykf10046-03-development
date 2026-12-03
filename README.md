# 案例归因台

本地文本分类模型根据标注案例判断问题归属类别，展示判断依据，并将低置信度预测交给人工复核。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/masking/               遮蔽试算工作台（凭单/收件簿/复核）
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/masking.py   遮蔽试算专用接口（关联核对/复核/补算）
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/masking.py  遮蔽复算凭单状态流转
│   ├── app/services/base.py     共享服务骨架
│   ├── app/store.py          内存数据仓库（SQLite 持久化）与示例数据
│   └── tests/                遮蔽试算服务层与 HTTP 集成测试
├── .gitignore
└── docker-compose.yml
```

## 遮蔽试算

质检员在「实体提取」页选中案例里的一个实体出现位置（同段文本出现多次时按出现序号区分），
系统生成**遮蔽复算凭单**，把遮蔽请求交给模型服务并在「模型收件簿」留痕，用遮蔽前后两次
预测核对该实体对归因分数的影响。

关键规则（状态流转全部位于 `app/services/masking.py`）：

- **位置随评分原文固化**：凭单创建时锁定案例原文快照与遮蔽区间（含原词），之后提取人员
  更正当前提取位置只改实体提取表，不回写凭单锁定位置，复核也不能悄悄换成当前位置的凭单。
- **回执关联核对**：模型晚到回执必须与原申请的请求编号、凭单、案例原文、遮蔽片段全部一致
  才写入；任一不符（含模型端未收件、新位置回执混搭）一律拒绝并把凭单置为「留待补算」。
- **两份材料齐全前不可采用**：原预测（类别+分数）与遮蔽预测都在，凭单才可供归因复核；
  人工复核可先领取凭证，但材料未齐或留待补算期间不能交回办理记录，须补齐依据（补算）后才能办。
- **试算不回写预测表**：原预测类别与分数原样保留，可通过 `/api/masking/predictions/{case_no}`
  核对其未因试算改变。
- 预测详情页的「遮蔽对照视图」展示试算前后分值、实际选中位置、收件簿与完整流转轨迹。

测试（无需额外依赖，用独立临时库，不污染开发数据）：

```bash
cd backend
.venv/bin/python -P tests/test_masking_e2e.py    # 服务层 65 项场景断言
.venv/bin/python -P tests/test_masking_http.py   # HTTP 集成（需先起服务）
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
| 案例登记 | `case` | 案例 | 案例描述、收集渠道、收件日期 |
| 分类树 | `category` | 类别 | 类别名称、父级类别、判定说明 |
| 标注样本 | `annotation` | 标注样本 | 案例编号、标注类别、标注人员 |
| 模型版本 | `model` | 模型版本 | 版本号、训练日期、训练样本数 |
| 预测结果 | `prediction` | 预测结果 | 案例编号、预测类别、置信度 |
| 置信度规则 | `confidence` | 置信度规则 | 规则名称、最低阈值、适用类别 |
| 人工复核 | `review` | 人工复核 | 预测编号、复核人员、复核意见 |
| 纠错反馈 | `feedback` | 纠错反馈 | 预测编号、错误说明、正确类别 |
| 性能指标 | `metric` | 性能指标 | 指标名称、当前值、基线值 |
| 实体提取 | `entity` | 实体提取 | 案例编号、实体名称、实体类型 |
| 关键词映射 | `keyword` | 关键词映射 | 关键词、映射类别、权重系数 |
| 批量处理 | `batch` | 批量处理 | 任务名称、案例数量、开始时间 |
| 数据来源 | `source` | 数据来源 | 来源名称、来源类型、接入方式 |
| 导出报告 | `export` | 导出报告 | 报告名称、时间范围、包含类别 |
| 审计追踪 | `audit` | 审计追踪 | 操作时间、操作类型、操作人员 |
| 阈值配置 | `threshold` | 阈值配置 | 配置名称、阈值参数、生效范围 |
| 重训触发 | `retrain` | 重训触发 | 触发原因、触发时间、新增样本数 |
| 对比视图 | `comparison` | 对比视图 | 对比名称、版本A、版本B |
| 标签建议 | `tag` | 标签建议 | 案例编号、建议标签、关联案例 |
| 超时提醒 | `overdue` | 超时提醒 | 案例编号、超时时长、提醒次数 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
