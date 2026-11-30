# 行格 · 展会定时团体通票换名复证

谷纸工艺周的三人入口组按时段接收团体名单。传真报名存在同名和不同写法，主票交还后若换名太晚，闸口容易放行交回者。需要一名陪同者的访客还可能持有有效票但同行人迟到。系统用同团原报名资料生成现场身份核对清单，把换名前交回、主管审证、同行核销结合起来。

## 启动

```sh
cp .env.example .env
docker compose up -d --build --wait
curl http://127.0.0.1:18609/health
docker compose exec -T backend python -m scripts.seed_demo
docker compose down -v --remove-orphans
```

网关 18609，Python 3.11 FastAPI 19609，PostgreSQL 18109。通过 `/openapi.json` 查看 HTTP API。PostgreSQL 保存事实记录和工作队列，Redis 用于任务进程健康探针，Nginx 转发 JSON 请求。在 `backend` 安装 `requirements.txt` 后可设置 `PROJECT_ID`、`DATABASE_URL`、`REDIS_URL`、`JWT_SECRET` 本地启动 API 和 `python -m core.queue_worker`。`SEED_DEMO` 控制合成数据导入。项目许可证见 LICENSE。

| 用户 | 口令 | 任务 |
|---|---|---|
| admin | admin-wangxu-demo | 建定时组、发票、实际核验替换身份 |
| operator | operator-wangxu-demo | 接报名资料、接收交回、发起比对和换名、登记闸口入场 |
| viewer | viewer-wangxu-demo | 查看缺省脱敏名单、候选证据、核销票据 |

## 入场日剧本

1. 09:30 检查 `GRP-RED` 纸桥展，10:00 东门入场。
2. 09:35 接收 `PASS-R1` 原持有人交回见证 `SIGNED-G17`。
3. 09:38 录入替补人的规范化姓名、报名来源、四位联络尾号，排队比对。
4. 09:40 从同团候选选 `VIS-ALT`，同时保留来自异团的同名人员与本团独立。
5. 09:45 主管现场验对 `FIX-G17-44`，确认换名。此时原持有人已无法核销。
6. 09:50 同行者 `VIS-ESC` 在东门先行验证，09:52 替补人在同一闸口核销。任一重复核销失败。

关系权重用 Fellegi–Sunter 对数比，根据 40 对仿真标注按字段估计同人和异人一致率，使用 Laplace 平滑。姓名使用 Unicode 规格化和比对阈值，来源和尾号精确比对。限定候选为同一活动组，低可信候选显式标为建议核验。所有替换均由独立主管检查现场证据。持票状态和跨角色签认见迁移 010、030 与 `domain/transfer.py`、`domain/gate.py`。身份数据均为虚构。
