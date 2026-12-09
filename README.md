# 声壤 · 口袋自然课堂土块叩听标签复核

松岩小学的自然小组收集仿土块教具，用叩听频带来辅助标签讲解。旧标签和听感偶尔不一致，待复核件可能直接混到正式格里，演示课后也无法判断刻过新签的版本。声壤保留模拟频带证据、隔离格、复测和转格。项目中的土样、频带和密度类别均为合成教学数据。

```sh
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:18517/health
docker compose exec -T backend python -m scripts.seed_demo
```

网关 18517、API 19517、数据库 18017。接口见 `/openapi.json`。账号 admin、operator、viewer 用账号加 `-hexin-demo` 作为演示密码，从 `POST /auth/login` 获取 JWT。操作员登记叩听和移动，管理员独立复核密度，旁观者查格。

1. 08:20 查 `/specimens/CLAY-4`，原密度签为空隙类。
2. `POST /specimens/CLAY-4/sound-check` 录六个频带值，检查 worker 预测的密实类和降维坐标。
3. `POST /sound-checks/{id}/cubby` 送 `CUBE-I` 单体复核格。直接送密实格和对照样的并行复核格请求均被拒。
4. 08:40 管理员命中同类别、置信度及不同于第一次的新读数，提交 `/density-slip`。新签与仍占用的位置分开记录。
5. 操作员将已更签件从独立格转到 `CUBE-D`。下一件样本现在可以进入复核格。
6. 下课后在 `GET /sound-checks/{id}` 查两段实物台账和新签，保留独立复查证据。

六频带标准化后用两成分因子分析，以正则化二次判别给类别。标准固定、种子 102 条模拟参照。对响度不一致的候选先单格放置，再由另一个人使用新测量复核。所用服务为 Nginx、FastAPI、worker、PostgreSQL、Redis。SQL、域和枚举在 backend。可单启 db 与 redis 以分别运行 `uvicorn main:app` 和 `python -m core.queue_worker`，环境见 `.env.example`。许可见 LICENSE。
