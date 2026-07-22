# JM QQ 群机器人

这个项目按 `仓库文档.md` 的需求实现：

- QQ 协议端：NapCat，使用 OneBot v11 反向 WebSocket 接入。
- 业务机器人：Python 服务，监听所有已加入群聊。
- 触发方式：群里 `@机器人 /jm 438696`，也可以用 `@机器人 /jm 关键词` 搜索并下载第一个匹配结果。
- 行为：下载对应 JM 漫画，按章节和页码顺序合成加密 PDF，然后上传为群文件。

## Windows 本机启动

当前 Windows 部署使用本机 Python 和 NapCat Node，不依赖 Docker。目录结构如下：

```text
bot/
├─ jm-bot/
└─ napcat-node/
```

1. 在 PowerShell 中准备 Python 环境：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
Copy-Item .env.example .env
```

2. 在 `.env` 中填写 `QQ_ACCOUNT` 等本机配置。账号密码不要写进仓库；NapCat 的登录态由其本地配置目录保存。

3. 将 NapCat 的 OneBot v11 反向 WebSocket 配置为：

```text
ws://127.0.0.1:8080/onebot/v11/ws
```

4. 启动两个进程：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-all.ps1
```

也可以分别运行 `scripts/start-bot.ps1` 和 `scripts/start-napcat.ps1`。需要开机启动时，可在 Windows 任务计划程序中分别调用这两个脚本；日志写入 `logs/`。

## Docker 启动

1. 准备配置：

```bash
cp .env.example .env
```

编辑 `.env`，至少填 `QQ_ACCOUNT`。不要把 QQ 密码写进仓库文件；NapCat WebUI 登录时再完成账号登录。

2. 启动：

```bash
docker compose up -d --build
```

3. 打开 NapCat WebUI：

```text
http://127.0.0.1:6099/webui/login.html
```

如果需要 token：

```bash
docker compose logs napcat
```

4. 在 NapCat WebUI 添加反向 WebSocket：

```text
ws://bot:8080/onebot/v11/ws
```

如果 `.env` 里设置了 `ONEBOT_ACCESS_TOKEN`，NapCat 侧也要填同一个 access token。

5. 群里测试：

```text
@机器人 /jm 438696
```

机器人无群白名单限制，所有加入的群聊都能触发。

## 本机 Python 启动

如果不想把业务机器人放进 Docker：

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
python -m jmrobot
```

这时 NapCat 的反向 WebSocket 地址改成：

```text
ws://127.0.0.1:8080/onebot/v11/ws
```

如果 NapCat 跑在 Docker 里而机器人跑在宿主机，群文件上传要求 NapCat 能看到 PDF 文件路径。最省事的方式是仍使用本仓库的 `docker-compose.yml`，它已经把 `storage/zips` 挂载到了两个容器的相同路径。

## 配置项

主要环境变量在 `.env.example` 中：

- `QQ_ACCOUNT`：机器人 QQ 号，用于 NapCat 启动。
- `ONEBOT_ACCESS_TOKEN`：可选，OneBot 连接令牌。
- `JM_PROXY`：可选，下载代理，例如 `127.0.0.1:7890`。留空表示不配置代理。
- `JM_AVS_COOKIE`：可选，JM 登录态 AVS cookie。
- `JM_DOWNLOAD_CONCURRENCY`：同时下载任务数，默认 `1`。
- `JM_DELETE_IMAGES_AFTER_PDF`：合成 PDF 后是否删除原始图片目录，默认 `true`。
- `JM_PDF_PASSWORD`：上传 PDF 的打开密码，默认 `jm`。

下载产生的 PDF 保存在 `storage/zips/`。目录名沿用旧配置；默认合成 PDF 后删除原始图片目录，保留 PDF 缓存。同一个 JM 号再次请求会直接复用 PDF；未加密的旧 PDF 缓存会自动补加密，旧 zip 缓存会自动转换成加密 PDF 后再上传。


## 致谢

感谢以下项目：

- [JMComic-Crawler-Python](https://github.com/hect0x7/JMComic-Crawler-Python)
- [NapCat-Docker](https://github.com/NapNeko/NapCat-Docker)
