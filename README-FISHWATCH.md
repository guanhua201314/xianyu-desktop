# FishWatch

FishWatch 是闲鱼实时监控桌面验证版。核心原则：关键词命中后立即进入本地出队，不等待 AI。

## 本地运行

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-fishwatch.txt
.venv/bin/python fishwatch_desktop.py
```

离线回放可直接双击或运行桌面入口；浏览器回退地址也只监听 127.0.0.1。

## 离线验收

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest -q tests/test_fishwatch_acceptance.py
python fishwatch_cli.py \
  --events handoff/acceptance/events.jsonl \
  --rules handoff/acceptance/rules.json \
  --csv demo.csv \
  --db data/fishwatch.sqlite3
python handoff/acceptance/check_export.py demo.csv
python handoff/acceptance/make_load.py load.jsonl
```

## 安全边界

- 默认只运行本地回放。
- 不会向真实钉钉群发送测试或生产消息，除非用户在界面中主动配置并点击测试。
- 不访问闲鱼真实商品数据，除非用户提供获准接入。
- 所有真实来源、真实钉钉和手机到达状态都必须在实测后更新。
