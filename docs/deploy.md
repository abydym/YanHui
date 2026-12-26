# 安放雁回

如果只是看看界面，在仓库根目录运行 `npm ci` 和 `npm run demo` 即可。下文用于接入一个真实邮箱。演示模式只包含虚构信件，不会读取服务器配置。

## 先看架构

```text
浏览器 → Cloudflare Access → Cloudflare Tunnel
                                     ↓
                         127.0.0.1:18081/yanhui/
                                     ↓
                            Python → IMAP over TLS
```

这套配置只接待一个身份，读取一个邮箱。示例使用 Linux、Python 3.11 及同机运行的 cloudflared。你还需要能配置 Access 和 Tunnel 的域名，以及一个允许 IMAP 登录的邮箱。构建前端可用另一台装有 Node.js 24 的电脑。

浏览器中的真实入口为 `https://mail.example.org/yanhui/`。请将示例域名换成自己的。不要把本机 Vite 演示服务接入公网。

## 1. 构建页面

在仓库根目录执行以下命令。

```sh
npm ci
npm run build
```

若另有可信的网页邮箱，可以在构建前设置 `VITE_WEBMAIL_URL`，例如 `https://mail.example.org/`。雁回会显示「写信与管理」，点击后跳转至该网址。变量会编入浏览器资源，里面只能放可公开的地址，不能带凭据、会话或登录参数。未设置时隐藏入口。

需要从其他机器部署时，保留以下相对目录。无需上传 node_modules、演示信件或测试文件。

```text
YanHui/
├── dist/                   # 整个构建目录，含 assets/
├── backend/
│   ├── features.py
│   ├── letters.py
│   ├── web_server.py
│   └── mailbox_worker.py
├── config.example.json
└── requirements.txt
```

## 2. 配置身份与邮箱

先在 Cloudflare Access 创建自托管应用，覆盖整个专用主机，或至少覆盖 `/yanhui` 和全部子路径。只允许预期的身份。主机上的其他同源页面也必须可信。请从应用设置取得 AUD，并核对团队域名。雁回读取 `Cf-Access-Jwt-Assertion`，通过团队公钥校验签名、发行方、受众、时间及用户身份。详见 [Cloudflare 的应用令牌验证说明](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/)。

在 Linux 服务器上，以将来运行雁回的普通用户执行以下命令。若配置已存在，跳过复制步骤。

```sh
cd ~/YanHui
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
install -d -m 700 ~/.config/yanhui
test -e ~/.config/yanhui/config.json || install -m 600 config.example.json ~/.config/yanhui/config.json
```

在服务器上用编辑器打开 `~/.config/yanhui/config.json`，填写以下字段。

| 字段 | 填写内容 |
| --- | --- |
| `host` | 浏览器访问的主机名，不含协议、端口或路径 |
| `issuer` | 团队的 HTTPS 地址，形如 `https://team-name.cloudflareaccess.com`，末尾不带斜杠 |
| `audience` | 该 Access 应用的 AUD |
| `email` | 允许登录网页的唯一邮箱身份 |
| `imap.host`、`imap.port` | IMAP over TLS 服务器和端口，通常为 993 |
| `imap.username` | 需要阅读的邮箱登录名，可与网页登录身份不同 |
| `imap.app_password` | 服务商签发的客户端授权码或应用专用密码 |

**公开版在服务器上以明文配置文件保存授权码。** 文件必须属于运行用户、权限设为 600，且不能是符号链接。不要将它放入仓库、镜像、截图或日志。优先使用可撤销、最小权限的专用凭据。只读指应用发出的操作，授权码本身仍可能具有写权限。只支持用户名加授权码登录，不包含 OAuth 登录流程。

## 3. 启动和路由

在服务器的项目目录先以前台方式启动。

```sh
MALLOC_ARENA_MAX=1 .venv/bin/python -B backend/web_server.py
```

另开一个终端执行 `curl -I http://127.0.0.1:18081/yanhui/`。没有 Access 身份时应返回 **403**。服务只监听回环地址。不要在路由器上开放 18081。

在同机 cloudflared 的现有 ingress 列表中，将下面的规则放在同主机兜底规则之前，保留其余服务。已有邮箱使用根路径时，这样可以让两个入口共存。保留浏览器原始 Host，不要将其覆写为 localhost。规则顺序和验证命令可参阅 [Cloudflare Tunnel 配置说明](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/local-management/configuration-file/)。

```yaml
- hostname: mail.example.org
  path: ^/yanhui(/.*)?$
  service: http://127.0.0.1:18081
```

在应用所在区域排除该路径的强制缓存规则，保留服务返回的 `private, no-store`。确保主机时钟准确，服务器可访问团队域名的 HTTPS 公钥端点及 IMAP 服务。代理日志中不要记录请求头、Cookie 或邮件内容。

## 4. 验收与维护

1. 用无痕窗口访问入口，确认未登录时先进入 Access。直接读取 API 不应得到信件。
2. 使用允许的邮箱身份登录，打开一封未读邮件。在原客户端刷新，确认未读标记不变。
3. 核对已发送与草稿箱能否打开。当前按常用中英文文件夹名称匹配，其他命名可在 `backend/mailbox_worker.py` 的 `FOLDERS` 中补充。
4. 从侧栏退出后重新访问，确认需要有效的 Access 会话。若根路径另有 Webmail，其应用会话由该服务独立管理。

长期运行可以用 systemd。下例放在 `~/.config/systemd/user/yanhui.service`，假定安装目录为 `~/YanHui`。先停止前台进程，再运行 `systemctl --user daemon-reload` 和 `systemctl --user enable --now yanhui.service`。若需要退出 SSH 后继续运行，确认该用户已配置 linger 或由系统服务管理。

```ini
[Unit]
Description=YanHui Mail

[Service]
WorkingDirectory=%h/YanHui
Environment=MALLOC_ARENA_MAX=1
ExecStart=%h/YanHui/.venv/bin/python -B backend/web_server.py
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=yes

[Install]
WantedBy=default.target
```

更新时先验证构建和测试，替换 dist 与后端后重启服务。撤回时先移除雁回独立路由，再停服务。不要删除原有邮箱或更改 MX。

## 读取限制

列表每次最多取 20 条，按服务器 UID 倒序。历史导入可能让顺序与原始发件日期不同。界面时间按 UTC+8 显示。邮件正文优先选择纯文本，其次从 HTML 提取文字。单个编码后文本部分最多读取 384 KiB，最多显示 10 万个字符。复杂的多段正文、签名和附件需在原邮箱查看。

服务暂时复用一个 IMAP 连接，约 55 秒空闲后释放。浏览器只主动持久化外观偏好，阅读中的信件仍存在于页面内存。共享设备上请退出并关闭页面。

## 离线测试

在含测试文件的源码目录运行 `.venv/bin/python -B -m unittest discover -s backend`。测试使用虚构的邮件、身份和密钥，不要求生产配置。部署到具体服务商之前，仍需按上方步骤验证兼容性。

## 写信与草稿

默认 `smtp` 为 null，仅提供读取功能。要写信，在服务器私有配置中将这一项改为如下对象。只支持隐式 TLS，发件人固定在服务端。不能把授权码放进前端环境变量。

```json
{
  "host":"smtp.example.org", "port":465,
  "username":"sender@example.org", "password":"REPLACE_LOCALLY",
  "sender":"sender@example.org", "name":"Sender"
}
```

先确认 IMAP 已识别草稿箱和已发送。写信窗口手动保存，只有雁回创建且能在本机回执中核对的草稿可续写。先保存新版再按 UID 清理旧版，缺少 UIDPLUS 时保留旧稿。其他客户端修改后可能需要重新打开，切勿同时编辑同一封信。

发送前需确认收件人。SMTP 接受后再向已发送写入副本，若服务商会自动保存，可能产生重复副本。结果未知请先核对，不要重复发送。服务器在 `~/.local/state/yanhui/receipts.db` 中保存操作编号、请求摘要、时间和状态，不保存已完成信件的正文。删除回执将使旧草稿无法在雁回续写。请保护该目录。

[回到雁回](../README.md)
