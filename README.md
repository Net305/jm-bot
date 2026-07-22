# JM QQ 群机器人

这个项目按 `仓库文档.md` 的需求实现：

- QQ 协议端：NapCat，使用 OneBot v11 反向 WebSocket 接入。
- 业务机器人：Python 服务，监听所有已加入群聊。
- 触发方式：群里 `@机器人 /jm 438696`，也可以用 `@机器人 /jm 关键词` 搜索并下载第一个匹配结果。
- 行为：下载对应 JM 漫画，按章节和页码顺序合成加密 PDF，然后上传为群文件。

## 部署方案

两种方案都可用：Docker Compose 便于迁移，源码部署便于直接查看和管理进程。不要把 QQ 密码写入 `.env`；首次登录在 NapCat WebUI 中扫码完成。

## 方案一：Docker Compose

此方案同时运行机器人和 NapCat，Windows 与 Linux 使用同一份 `docker-compose.yml`。

### Windows

1. 安装 Git 和 Docker Desktop，并确认 Docker Desktop 正在运行 Linux 容器。

2. 在 PowerShell 中下载项目并创建配置：

```powershell
git clone https://github.com/Net305/jm-bot.git
Set-Location jm-bot
Copy-Item .env.example .env
notepad .env
```

3. 在 `.env` 中至少填写：

```dotenv
QQ_ACCOUNT=你的机器人QQ号
```

4. 构建并启动：

```powershell
docker compose up -d --build
docker compose ps
docker compose logs -f napcat
```

### Linux

1. 安装 Git、Docker Engine 和 Docker Compose 插件，并确认当前用户可以执行 `docker compose`。

2. 下载项目并创建配置：

```bash
git clone https://github.com/Net305/jm-bot.git
cd jm-bot
cp .env.example .env
nano .env
```

3. 在 `.env` 中至少填写 `QQ_ACCOUNT=你的机器人QQ号`，然后启动：

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f napcat
```

### 完成 NapCat 配置

1. 打开 `http://127.0.0.1:6099/webui/`。不要把 6099 端口直接暴露到公网；远程 Linux 服务器建议先建立 SSH 隧道：

```bash
ssh -L 6099:127.0.0.1:6099 用户名@服务器地址
```

2. WebUI token 可从 `docker compose logs napcat` 查看。进入 WebUI 后扫码登录 QQ。

3. 进入“网络配置”，新建并启用“WebSocket 客户端”，URL 填写：

```text
ws://bot:8080/onebot/v11/ws
```

4. 如果 `.env` 设置了 `ONEBOT_ACCESS_TOKEN`，NapCat 中必须填写相同 token。

5. 常用维护命令：

```bash
docker compose logs -f bot napcat
docker compose restart
docker compose down
```

## 方案二：源码部署

此方案让 Python 机器人直接运行在宿主机，NapCat 也安装在同一台机器。NapCat WebUI 默认为 `http://127.0.0.1:6099/webui/`，WebSocket 地址使用 `127.0.0.1`。如果 `.env` 设置了 `ONEBOT_ACCESS_TOKEN`，NapCat 中必须填写相同 token。

### Windows

1. 安装 Git、Python 3.12，以及 [NapCatQQ Desktop](https://github.com/NapNeko/NapCatQQ-Desktop/releases) 或 [NapCat Windows 无头包](https://github.com/NapNeko/NapCatQQ/releases)。

2. 在 PowerShell 中安装机器人：

```powershell
git clone https://github.com/Net305/jm-bot.git
Set-Location jm-bot
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
Copy-Item .env.example .env
notepad .env
```

3. 在 `.env` 中填写 `QQ_ACCOUNT`，然后启动机器人：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-bot.ps1
```

4. 启动 NapCat，在 WebUI 中扫码登录，然后在网络配置中新增并启用 WebSocket 客户端：

```text
ws://127.0.0.1:8080/onebot/v11/ws
```

5. 使用本仓库的无头 NapCat 布局时，目录应为：

```text
bot/
├─ jm-bot/
└─ napcat-node/
   ├─ node.exe
   └─ index.js
```

此布局可直接运行 `scripts/start-all.ps1`。需要开机启动时，在任务计划程序中分别调用 `scripts/start-bot.ps1` 和 `scripts/start-napcat.ps1`。

### Linux

以下命令以 Ubuntu/Debian 和项目位于 `~/jm-bot` 为例。

1. 安装依赖并部署机器人：

```bash
sudo apt update
sudo apt install -y git curl python3 python3-venv
cd ~
git clone https://github.com/Net305/jm-bot.git
cd jm-bot
python3 -m venv .venv
.venv/bin/pip install -e .
cp .env.example .env
nano .env
```

2. 在 `.env` 中填写 `QQ_ACCOUNT`，然后安装 NapCat Shell。运行官方安装器后选择 Shell 直接安装，并安装 TUI-CLI：

```bash
curl -o napcat.sh https://nclatest.znin.net/NapNeko/NapCat-Installer/main/script/install.sh
sudo bash napcat.sh --tui
```

支持的发行版和最新参数以 [NapCat Shell 官方文档](https://napneko.github.io/guide/boot/Shell) 为准。

3. 先手动启动机器人验证：

```bash
cd ~/jm-bot
.venv/bin/python -m jmrobot
```

4. 在安装器/TUI 中启动 NapCat，通过 WebUI 扫码登录，然后新增并启用 WebSocket 客户端：

```text
ws://127.0.0.1:8080/onebot/v11/ws
```

5. 验证成功后，将机器人注册为用户服务：

```bash
mkdir -p ~/.config/systemd/user
nano ~/.config/systemd/user/jmrobot.service
```

写入：

```ini
[Unit]
Description=JM QQ Robot
After=network-online.target

[Service]
WorkingDirectory=%h/jm-bot
ExecStart=%h/jm-bot/.venv/bin/python -m jmrobot
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
```

启用服务，并允许退出 SSH 后继续运行：

```bash
systemctl --user daemon-reload
systemctl --user enable --now jmrobot
sudo loginctl enable-linger "$USER"
journalctl --user -u jmrobot -f
```

NapCat 的自启动在安装器/TUI 中启用；也可按照官方文档注册 `napcat.service`。

## 验证

在机器人已加入的群中发送：

```text
@机器人 /jm 438696
@机器人 /jm 搜索关键词
```

机器人无群白名单限制，所有已加入的群聊都能触发。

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
