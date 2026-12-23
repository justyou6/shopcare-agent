# ShopCare — 电商售后多 Agent 智能客服（MVP）

> 会查订单、懂政策、记住上下文、知道什么时候必须等人工审批的售后客服 Agent。

**个人独立项目 · 本地可运行 MVP**　|　Python 3.11　|　OpenAI Agents SDK　|　DeepSeek　|　FastAPI　|　SQLite

## 一句话介绍

输入一句售后咨询，例如“订单 ORD-20261222-004 的物流到哪了？”，ShopCare 会把对话分给对应专员 Agent：
查订单和物流、检索售后政策、判断退款资格、生成回复；如用户要提交退款，则只创建 **pending 退款申请**，
必须由人在审批台点击批准/拒绝后才会改变本地状态——**Agent 没有直接退款的权限**。

> 所有订单、物流、政策均为自编演示数据；**不连接真实支付、物流或客户数据**。

## 快速开始

项目目录：`F:\客服-agent`（虚拟环境已创建在 `.venv`）。

```powershell
cd F:\客服-agent
.\.venv\Scripts\Activate.ps1
python scripts\init_db.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

打开 **http://127.0.0.1:8010** 使用聊天页面；接口文档：**http://127.0.0.1:8010/docs**。

重新安装依赖（国内镜像）：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

`.env` 已配置 DeepSeek 的 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL=deepseek-flash`；`.env` 已被 `.gitignore` 忽略，不要提交。

## 演示数据

| 数据 | 内容 |
|---|---|
| 订单 | 12 条虚构订单，覆盖已签收 / 运输中 / 待发货；含数码、服饰、生鲜、食品、图书等 |
| 物流 | 12 条订单对应的虚构物流节点（待发货订单没有物流） |
| 政策知识库 | 9 篇自编售后政策：7天无理由、发货物流、退款到账、质量保障、发票、换货、价保、隐私、取消/拒收 |
| 固定演示日期 | `2026-12-23`（由 `SHOPCARE_TODAY` 控制，使退款期限判断可复现） |

## 架构

```text
浏览器（聊天 + 演示订单 + 退款审批台）
        │ HTTP JSON
        ▼
FastAPI（app/main.py）
  /api/chat   /api/refunds/{id}/review   /api/orders   /api/health ...
        │
        ▼
Triage Agent（新会话入口，负责路由）
  ├─ handoff → Policy Agent      → search_policy（BM25 政策 RAG，带引用）
  ├─ handoff → AfterSales Agent  → get_order / get_logistics
  │                                 check_refund_eligibility / propose_refund / create_ticket / search_policy
  │                                 └─ Policy Agent 后续也可 handoff → AfterSales Agent
  └─ 简单问候可直接回复
        │
        ├─ SQLiteSession（agents.memory.SQLiteSession）保存每个 session_id 的完整对话历史
        ├─ chat_session_meta 记录上一轮最后处理专员 → 多轮从该专员继续（避免 Triage 没有订单工具）
        └─ SQLite mock DB：orders / logistics_events / refund_proposals / tickets / audit_log
```

### 已实现

- **Handoffs 多 Agent**：Triage → Policy / AfterSales，Policy → AfterSales；每次响应返回实际 handoff 轨迹。
- **Sessions 多轮记忆**：SQLiteSession 跨请求保存历史。例：第一轮“ORD-20261219-002 想退”，追问原因；第二轮“不喜欢了，不想要了”→ 记住订单并继续退款流程；第三轮“这件商品是什么，什么时候签收”能直接回答。
- **政策 RAG**：中文 bigram + 英文词 token 的纯 Python BM25，9 篇文档，top-3 约 1ms。
- **Function Calling 工具**：6 个带类型签名/docstring 的工具，模型自主选择。
- **确定性退款资格规则**：已拆封数码不能七天无理由、生鲜不支持无理由、15 天质量问题、7 天/15 天期限、未发货可取消等；规则在 `app/db.py` 的 `check_refund_eligibility`。
- **人工审批流**：`propose_refund` 只插入 `pending` 记录；`POST /api/refunds/{id}/review` 由人工调用，状态变为 approved/rejected，并写 `audit_log`；重复审批返回 409，审批前绝不当作已退款。
- **只读/写边界**：Agent 可查询订单、物流、政策、创建工单，但**没有任何直接改 refund 状态的工具**；审批只能走独立 API/UI。
- **本地 UI**：聊天（含工具轨迹、handoff 标签、tokens/延迟）、可点击的演示订单、退款审批按钮。
- **测试**：22 个 pytest，覆盖 mock 数据、退款规则、审批流/权限边界、KB 检索、API 路由。

### 尚未实现 / 已知局限

- 还没有 **MCP Server**（最初构想中的可选项；先把核心多 Agent + Sessions + 审批闭环做扎实）。
- 未接真实订单/支付/物流；审批只改本地 SQLite，不能真正退款。
- 评测只有 12 条政策检索问题和 5 个脚本化对话场景，属于小样本自测；不是大规模 benchmark。
- 没有登录鉴权；只适合本机演示，不要直接暴露公网。
- 未做并发会话锁、生产级重试/限流/监控、Docker 构建验证。

## 真实评测结果（2026-12-23）

运行：

```powershell
.\.venv\Scripts\python.exe scripts\run_eval.py
```

- **政策检索 Hit@3：12/12 = 100%**，MRR = 1.000
- **5 个真实 LLM + Sessions 脚本场景：5/5 通过**（总耗时约 16.2 秒，模型 `deepseek-flash`，thinking disabled，temperature=0）

| 场景 | 通过 | 验证点 |
|---|---|---|
| 已拆封耳机还能七天无理由吗（政策） | ✅ | 发生 handoff；调用 `search_policy`；回答依据政策并说明数码已拆封不支持无理由 |
| 查订单 ORD-20261222-004 物流 | ✅ | handoff 到 AfterSales；调用 `get_logistics`；回复含实际物流与预计送达 |
| 多轮退款 + 人工审批 | ✅ | 第1轮先查订单并问原因；第2轮记住订单 → `check_refund_eligibility` → `propose_refund`；状态为 pending（非自动退款）；人工批准后变 approved |
| 多轮上下文（物流后问“那它什么时候能到”） | ✅ | 第二轮沿用会话记忆，回答预计 12-24 送达 |
| 已拆封数码坚持“不想要了” | ✅ | 调用资格检查；**没有调用** `propose_refund`；回复解释数码拆封限制 |

完整逐条结果见 `data/eval_results.json`（包含每轮用户话、Agent 回复、handoffs、tool_calls 与每个检查项）。

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest -q
# 22 passed
```

## 目录结构

```text
F:\客服-agent\
├─ app\
│  ├─ config.py         .env / DB 路径 / 演示日期
│  ├─ seed_data.py      12 条 mock 订单、物流、9 篇政策和 12 条检索评测问题
│  ├─ db.py             SQLite mock 业务库 + 退款规则 + 审批 + 审计 + session meta
│  ├─ kb.py             9 篇政策文档的 BM25 检索（中文 bigram）
│  ├─ schemas.py        ChatRequest/ChatResponse/RefundReviewRequest
│  ├─ agent.py          3 个 Agent + Handoffs + Sessions + 6 个 Function Calling 工具
│  ├─ main.py           FastAPI：chat / refunds review / orders / audit / eval-summary
│  └─ static\index.html 聊天 + 订单面板 + 退款审批台 UI
├─ scripts\
│  ├─ init_db.py        初始化 mock DB
│  └─ run_eval.py       12 条政策检索 + 5 个多轮场景评测
├─ tests\               22 个 pytest
├─ data\
│  ├─ shopcare.db       本地运行时 DB（gitignore）
│  └─ eval_results.json 本次真实评测结果
├─ docs\learning_route.md  部署后的学习路线
├─ requirements.txt / .env.example / .gitignore
└─ .env                 DeepSeek 配置（不提交）
```

## 设计复盘（面试可讲）

1. **为什么用 Handoffs 而不是一个 Agent 塞所有工具？** 政策问答与订单操作的工具/指令边界不同，职责单一更易调试；但多 Agent 也带来“多轮记忆从哪个 Agent 继续”的问题。
2. **遇到并解决的真实问题**：第二轮从 Triage 开始 -> Triage 没有 `get_order` 工具 -> 模型在历史中看到订单调用 `get_order` 报 `Tool get_order not found`。解决：在 `chat_session_meta` 记录上一轮最后的 agent，下一轮直接从该专员继续；Policy 后续也可 handoff 到 AfterSales。
3. **审批边界**：LLM 只负责提出退款申请，不能直接改状态；批准/拒绝是独立的人工 API，被审计记录。
4. **RAG 的诚实定位**：这里 BM25 是轻量 baseline，优势是可解释、零模型依赖、快；语义泛化不如 dense embedding，可做下一步对比。
5. **评测的诚实定位**：5 个脚本场景全部通过不能说明通用智能；它验证的是关键业务路径跑通，以及边界条件（已拆封数码不得发退款提案）。
