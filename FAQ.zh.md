# 🤖 Astron RPA 常见问题解答 (FAQ)

> 💡 **提示：** 带有 🆕 标记的为本次新增内容，带有 🔄 标记的为本次更新内容。

## 📚 文档目录

- [🔧 安装与部署](#-安装与部署)
- [👥 客户端相关](#-客户端相关)
- [⚡ 性能与加载](#-性能与加载)
- [📖 功能使用](#-功能使用)
- [🐛 故障排查](#-故障排查)
- [📞 获取帮助](#-获取帮助)

---

## 🔧 安装与部署

### Q: 开源版本客户端是否能在 Linux 上运行？

**A:** ❌ **暂时不行！** 开源版本的 Astron RPA 客户端目前仅支持 Windows 系统。

**支持的系统：**
- ✅ Windows 10/11

### Q: 🆕 服务端 atlas 容器启动后自动退出正常吗？

**A:** ✅ **正常！** Atlas 容器用于数据库 Schema 迁移，任务完成后会自动退出。只要日志显示 "Schema is synced" 即表示成功。

### Q: 🆕 Kubernetes 部署中，普通代理路由正常，但网关鉴权报 DNS 错误怎么办？

**A:** 仓库提供的网关配置面向 Docker Compose。[共享 HTTP 配置](docker/volumes/nginx/includes/http-common.conf) 中的 `resolver 127.0.0.11 valid=5s;` 使用 Docker 内置 DNS 地址，不是集群 DNS 地址。鉴权脚本通过 Lua HTTP 客户端在请求时解析 `robot-service`；Nginx upstream 能正常访问，并不代表这个运行时解析器也能解析同一个名字。

迁移到 Kubernetes 时，请调整挂载进网关 Pod 的配置：

1. 查看网关 Pod 的 DNS 配置和后端 Service；将下面的命名空间及 Pod 占位符替换为实际值：

   ```sh
   kubectl -n <namespace> exec <gateway-pod> -- cat /etc/resolv.conf
   kubectl -n <namespace> get service robot-service
   ```

2. 将挂载的 `includes/http-common.conf` 中的 Docker resolver 替换为该 Pod 可访问的 `nameserver` IP。例如，**仅当 Pod 中显示的是 `10.96.0.10` 时**，配置为：

   ```nginx
   resolver 10.96.0.10 valid=5s;
   ```

   请使用实际的集群或 NodeLocal DNS 地址，不要换成公共 DNS，并检查网络策略是否允许访问该 DNS 服务。

   使用仓库提供的 Linux OpenResty 镜像时，也可将该指令替换为 `resolver local=on valid=5s;`，在加载配置时读取 `/etc/resolv.conf` 中的 nameserver。这个 [OpenResty 扩展](https://github.com/openresty/openresty/blob/v1.27.1.1/README.markdown#resolvconf-parsing)不适用于原版 Nginx，也不会增加 DNS 搜索后缀展开能力。

3. 在挂载的 [`lua/auth_handler.lua`](docker/volumes/nginx/lua/auth_handler.lua) 中，将 `getUserUrl` 的主机名改为 Service 的完整 DNS 名称，例如 `robot-service.rpa.svc.cluster.local`。将 `rpa`、`cluster.local` 替换为实际命名空间和集群域名，并保留实际 Service 端口及 `/api/robot/user/info` 路径。Lua 的运行时查询不会像系统解析器一样展开 Pod 的 DNS 搜索后缀，所以只替换 resolver IP 后，短名称仍可能解析失败。其他 Lua HTTP 地址也应检查。不要固定 Pod IP，Pod 重建后地址会变化。

4. 在网关容器中用 `nginx -T` 确认生效配置，运行 `nginx -t` 校验，再按部署流程重新加载或滚动更新网关。随后通过网关重试需要鉴权的请求，并查看错误日志；仅验证后端直连成功不能覆盖 Lua 鉴权链路。

如果后端使用 HTTPS，请配置正确的 CA 信任和证书主机名校验。关闭证书校验或改走公网地址不能解决 DNS 解析问题。

参考 [Nginx resolver 指令](https://nginx.org/en/docs/http/ngx_http_core_module.html#resolver)和 [Kubernetes Service DNS 文档](https://kubernetes.io/zh-cn/docs/concepts/services-networking/dns-pod-service/)。此处是部署排障说明，仓库内的 Compose 文件不是 Kubernetes 部署清单。

### Q: 🆕 Agent 服务端无法连接 RPA 服务？

**A:** 请按以下顺序检查 Agent、RPA 服务端和客户端是否使用了同一个可达地址：

1. **确认 RPA 服务端正常运行**

   先检查 RPA 服务端各组件是否正常启动，重点查看异常退出的容器及其日志。默认公网 HTTPS 网关端口为 `443`；`32742` 是默认仅绑定回环地址的 HTTP 迁移端口。

2. **配置 Agent 访问 RPA 的地址**

   在 Agent 部署目录的 `.env` 中，将 `RPA_URL` 设置为 **Agent 服务端能够访问** 的 RPA 地址：

   ```env
   RPA_URL=https://rpa.example.com
   ```

   远程或容器化部署时不要填写 `localhost`：它通常指向 Agent 容器或 Agent 所在主机自身，而不是 RPA 服务端。

3. **配置 RPA 客户端访问服务端的地址**

   在 RPA 客户端安装目录的 `resources/conf.yaml` 中，将 `remote_addr` 指向同一套 RPA 服务端网关：

   ```yaml
   remote_addr: https://rpa.example.com/
   skip_engine_start: false
   ```

4. **验证网络并重新加载配置**

   从 Agent 所在机器或容器验证该地址和端口可达，并检查防火墙、反向代理及 Docker 网络配置。修改 `.env` 后需要重新创建或重启相关 Agent 服务；修改 `conf.yaml` 后请重启 RPA 客户端。

如果仍无法连接，请同时收集 Agent 侧调用日志、RPA 服务端容器日志和客户端 `data/logs`，确认失败发生在地址解析、网络连接、鉴权还是任务执行阶段。

### Q: 🆕 客户端安装卡在最后一步很久？

**A:** 

请尝试：
1. 卸载旧版本
2. 手动删除安装目录下的 `data` 文件夹
3. 重新运行安装包

### Q: 安装时提示 Windows Installer 程序包有问题？

**A:**
这通常是因为系统缺少必要的运行时组件。
**解决方案：** 请下载并安装/更新 [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/en-us/microsoft-edge/webview2/)。

### Q: 🆕 本地构建客户端后启动出现 404 NotFound？

**A:** 
不建议在本地自行构建客户端，可能会遇到配置或环境问题。
建议直接从 [Release 页面](https://github.com/iflytek/astron-rpa/releases) 下载官方提供的稳定版安装包（如 v1.1.2+）。

### Q: 🆕 离线内网环境下可以部署和运行 RPA 吗？如何导入镜像？

**A:** ✅ **可以！**
在离线环境下，需要在有网环境使用 `docker save` 导出镜像包，并在内网使用 `docker load` 导入。导入后请使用 `docker images` 检查镜像 Tag 是否完整，如果出现无名称（dangling）镜像，请使用 `docker tag` 重新打标签。

### Q: 🆕 本地构建客户端 (`build.bat`) 时，安装 `pywinhook`、`psycopg2` 等依赖报错失败？

**A:**
1. **C++ 编译环境**：确保已安装 Microsoft Visual C++ 14.0 或更高版本（包含 MSVC v143 和 Win10/11 SDK）。
2. **权限问题**：请使用管理员权限（Administrator）运行构建脚本。
3. **可选数据库驱动**：Oracle、PostgreSQL、SQL Server 和 Access 驱动属于可选依赖，只需安装流程使用的驱动，见下方的数据库驱动说明。

### Q: 数据库流程需要安装哪些驱动？

**A:** 驱动应安装在客户端实际执行流程的 Python 环境中。

| 数据库 | Python 依赖 | 组件 extra |
| --- | --- | --- |
| SQLite | 标准库，无需单独安装 | — |
| MySQL | `pymysql`，默认安装 | — |
| Oracle | `cx_Oracle` | `oracle` |
| PostgreSQL | `psycopg2-binary`，导入名为 `psycopg2` | `postgresql` |
| SQL Server / Access | `pyodbc` | `sqlserver` / `access` |

extra 定义见 [astronverse-database/pyproject.toml](engine/components/astronverse-database/pyproject.toml)。驱动缺失或加载失败时，错误信息会提示具体安装包；若已安装，请检查驱动是否支持客户端的 Python 版本、位数，以及所需的 Oracle Client 或 ODBC 库。安装到其他 Python 环境不会使该驱动在流程中可用。

### Q: 🆕 开源版 RPA 支持前后端分离部署以便于二次开发调试吗？

**A:** ✅ **支持！**
前后端分离模式在开发调试场景下是完全支持且推荐的，可以独立运行和调试前端与后端代码。请确保拉取最新代码进行配置。

### Q: 🆕 客户端可以装在云桌面 / 虚拟机上吗？

**A:** ✅ **可以。** 官方大量测试就跑在云桌面环境上（如腾讯云桌面）。

需要注意：
- **系统版本**：建议 Windows 10 1809 及以上版本，过低的系统版本可能出现登录卡住、界面异常等问题。
- **本地能跑、云上不能跑**时，优先按下面顺序排查：
  1. 确认云主机系统版本是否满足上面的要求；
  2. 取客户端日志 `%APPDATA%\astron-rpa\logs`（或安装目录下 `data\logs`）；
  3. 日志为空往往说明进程根本没起来，请携带系统版本 + 安装方式在 issue 或社群中反馈。

### Q: 🆕 手工构建客户端报错 `Cannot compute electron version from installed node modules`？

**A:** 这是 `electron-builder install-app-deps` 阶段的报错，说明 `packages/electron-app` 下的 Electron 依赖没有装全，通常不是代码问题，而是构建环境不完整。

**排查清单：**
1. **确认 pnpm 已安装且在 PATH 中**（最常见原因）：`pnpm --version` 能正常输出；仅安装未配置环境变量时，构建脚本会一闪而过或中途失败。
2. **确认 Node.js 版本 ≥ 22、pnpm ≥ 9**，详见 [`BUILD_GUIDE.zh.md`](./BUILD_GUIDE.zh.md)。
3. **先装依赖再构建**：确保前端依赖安装步骤成功执行，再执行构建。
4. 构建客户端**不需要 Java 和 Docker**，缺少这两项不影响客户端构建。

> 💡 如果直接双击运行构建脚本窗口一闪而过，改到项目根目录用命令行执行 `./build.bat -p xxx -s xxx`，这样能看到完整报错。

---

## 👥 客户端相关

### Q: 是否需要安装客户端？

**A:** ✅ **需要！** RPA 目前没有 Web 版本，需要客户端运行。

### Q: 🆕 开源版与企业版 RPA 有区别吗？

**A:** 开源版 RPA 客户端与平台版通用，但需注意配置对应的服务端地址。

---

### Q: 🆕 官网公告星辰 RPA 已升级为星辰 Cowork、老版本不再更新，开源版会受影响吗？

**A:** 不会。该公告针对的是星辰 RPA **SaaS 版本**：SaaS 版本已全新升级为星辰 Cowork，原 SaaS 版本将不再提供功能更新，登录验证码也将逐步停止服务。SaaS 用户请改用账号密码登录，或直接访问星辰 Cowork 使用新版本，并于 **2026 年 10 月 15 日前**完成迁移。

**星辰 RPA 开源版本将继续维护和更新，不受该公告影响。** 开源版使用自行部署的服务端与 Casdoor 认证，不依赖 SaaS 的登录服务。

---

### Q: 我是否一定需要手动构建客户端？

**A:** ✅ **不需要！** 您可以直接下载 [Release 版本](https://github.com/iflytek/astron-rpa/releases) 的 msi 安装包直接安装。

---

### Q: 如何快速部署最新的代码？

**A:** 

#### 服务端更新方式 1️⃣：快速更新（下载最新镜像）

适合生产环境，最简单快速的更新方法。

```bash
# 1. 停止旧容器
docker-compose down

# 2. 删除旧镜像（可选，如果想清理本地镜像）
docker rmi ghcr.io/iflytek/astron-rpa/openapi-service:latest
docker rmi ghcr.io/iflytek/astron-rpa/ai-service:latest
docker rmi ghcr.io/iflytek/astron-rpa/robot-service:latest

# 3. 启动新容器并自动下载最新镜像
docker-compose up -d
```

#### 服务端更新方式 2️⃣：本地编译（适合开发者）

允许自定义修改，适合开发测试环境。

```bash
# 1. 拉取最新代码
git pull origin main

# 2. 进入 docker 目录
cd docker

# 3. 编辑 docker-compose.yml
# - 注释掉 image 行
# - 取消注释 build 部分

# 示例配置：
# services:
#   openapi-service:
#     # image: ghcr.io/iflytek/astron-rpa/openapi-service:latest
#     build:
#       context: ..
#       dockerfile: backend/openapi-service/Dockerfile

# 4. 本地编译并启动
docker-compose up -d --build

# 5. 等待编译完成（可能需要几分钟）
docker-compose logs -f
```

> 💡 **更新提示：** 
> - 方式 1️⃣ 最快速，适合生产环境
> - 方式 2️⃣ 允许自定义修改，适合开发者
> - 更新过程中数据库数据会保留（mysql 容器数据在 volumes 中）

#### 服务端更新方式 3️⃣：使用 ATLAS 更新数据库

快速更新数据库模式，启动 ATLAS 容器进行自动迁移。

```bash
# 1. 启动 ATLAS 容器进行数据库迁移
docker-compose up -d atlas

# 2. 查看 ATLAS 迁移日志（确保迁移成功）
docker-compose logs -f atlas
```

> 💡 **ATLAS 说明：**
> - ATLAS 是数据库版本管理工具，用于自动执行数据库迁移脚本
> - 每次服务端更新时，数据库模式可能会有变化，需要通过 ATLAS 进行更新
> - 数据库中的现有数据会被保留，仅更新表结构和模式

---

#### 客户端更新方式 1️⃣：直接更新 Python 包

快速开发调试，仅修改部分包。

如果你修改了 `engine` 目录下的 Python 包（如 `workflowlib`、`executor` 等），可以直接复制到客户端的 Python 环境中：

```bash
# 以修改 workflowlib 为例
# 1. 找到源代码位置
# engine/shared/astronverse-workflowlib

# 2. 复制到客户端安装目录
# 从：\astron-rpa\engine\shared\astronverse-workflowlib\src\astronverse\workflowlib
# 复制到：C:\Program Files\Astron RPA\data\python_core\Lib\site-packages\astronverse\workflowlib
```

**常见包及其位置：**

| 📦 包名 | 📂 源代码位置 | 🎯 目标位置 |
|---------|----------|--------|
| workflowlib | `engine/shared/astronverse-workflowlib/src/astronverse/workflowlib` | `<安装目录>/data/python_core/Lib/site-packages/astronverse/workflowlib` |
| executor | `engine/servers/astronverse-executor/src/astronverse/executor` | `<安装目录>/data/python_core/Lib/site-packages/astronverse/executor` |
| browser | `engine/components/astronverse-browser/src/astronverse/browser` | `<安装目录>/data/python_core/Lib/site-packages/astronverse/browser` |
| 其他包 | `engine/<?>/astronverse-*/src/astronverse/*` | `<安装目录>/data/python_core/Lib/site-packages/astronverse/*` |

> 💡 **重启提示：** 
> - 如果是 Servers 中的包，更新后需要重启客户端以加载新的包

---

#### 客户端更新方式 2️⃣：重新打包安装

多个包更新或需要完整版本时使用。

如果修改的内容较多或者想要完整更新客户端，可以通过 `build.bat` 打包新的客户端 msi 安装包：

```bash
# 1. 在项目根目录运行
.\build.bat

# 2. 等待编译完成（可能需要 10-30 分钟）
# 新的 msi 安装包会生成在 build/dist/ 目录下

# 3. 使用新生成的 msi 安装包覆盖安装
# - 直接运行 build/dist/*.msi 文件
# - 或替换到发布目录供其他用户下载
```

---

#### 更新方式对比表

| 🔄 更新方式 | 🎯 适用场景 | ⚡ 速度 | 📚 复杂度 |
|---------|---------|------|--------|
| 直接复制 Python 包 | 快速开发调试，仅修改部分包 | 🚀 快 | 🟢 简单 |
| 重新打包 msi | 多个包更新，需要完整版本 | 🐢 慢 | 🟡 中等 |
| 下载新 Release | 发布新版本，生产环境更新 | 🔄 中 | 🟢 简单 |

> 💡 **最佳实践：** 
> - 🔨 **开发阶段** → 使用"直接复制"快速迭代
> - ✅ **功能完成** → 使用"build.bat"打包成完整安装包
> - 🚀 **生产环境** → 使用官方 Release 版本

---

## ⚡ 性能与加载

### Q: 为什么软件打开卡在加载？

**A:** 

**以下是几种实践中遇到过的情况：**

#### 1️⃣ 未修改 conf.yaml 中的 **remote_addr**

**❌ 问题现象：** 客户端卡在加载页面

**✅ 解决方案：** 安装好后在安装目录下的 `resources/conf.yaml` 中修改服务端地址：

```yaml
remote_addr: https://rpa.example.com/
skip_engine_start: false
```

---

#### 2️⃣ 服务端还没启动完全

**❌ 问题现象：** 新启动的服务还在初始化中

**✅ 解决方案：** 等待一段时间后重启客户端

---

#### 3️⃣ 未修改 .env 中的 CASDOOR_EXTERNAL_ENDPOINT

**❌ 问题现象：** 认证服务无法访问

**✅ 解决方案：**

```bash
# 在 .env 中配置 Casdoor 的公网 HTTPS 地址
CASDOOR_EXTERNAL_ENDPOINT="https://auth.example.com:8443"
```

---

## 📖 功能使用

### Q: 🔄 为什么拾取不到网页元素？为什么运行网页原子能力总是失败？

**A:** 

🔴 **很可能是你没有安装浏览器插件**

![](./docs/images/browser-plugin.png)

**其他常见原因：**
1. **显示设置：** 确保电脑显示器缩放比例为 **100%**。
2. **模式选择：** 抓取网页内容请使用"浏览器插件"模式；抓取浏览器本身（如地址栏）请使用"桌面元素"模式。

其他网页自动化说明可详见 [官方使用指南](https://www.iflyrpa.com/docs/quick-start/web-automation.html)

### Q: 如何获取已打开的浏览器，同时保持窗口位置和焦点？

**A:** 在“获取已打开的浏览器对象”（`BrowserSoftware.get_current_obj`）中关闭“置顶并最大化窗口”（`activate_window`）。该参数默认 `True`，未保存此参数的旧流程也使用默认值。设为 `False` 时，仅获取浏览器对象，不改变窗口焦点和大小；执行时仍需保持安装了 AstronRPA 插件的窗口中目标页面处于活动状态。若设计器中没有该选项，请同步更新组件元数据和匹配的客户端代码，见[元数据使用说明](engine/README.zh.md)。

### Q: 为什么“仅未读邮件”查询会重复返回同一批邮件？

**A:** 未开启“标记为已读”（`mask_as_read_flag`）时，接收邮件使用 `BODY.PEEK[]`，保持邮件未读状态，因此重复查询可能再次返回这些邮件。需要按未读状态消费邮件时，请开启该选项；仅最终匹配并返回的邮件会被标记，扫描但未返回的邮件不会。

从使用 `RFC822` 获取邮件的版本升级时，旧流程不能再依赖读取内容隐式标记已读，需显式配置该选项。只读接入要求保持此选项关闭，应由调用方自行去重。

### Q: 🆕 如何处理网页截图与验证码？

**A:**

1. 使用“网页截图”原子能力。
2. 对于 Canvas 上的文本或特殊验证码，可结合 OCR 或大模型图像识别能力处理。

### Q: 🆕 机器人如何操作具有懒加载（Virtual List）特性的网页下拉菜单？

**A:**

对于渲染选项超过一定数量（如 200 个），但实际 HTML 仅渲染视口内少数几个（如 10 个）的“懒加载”下拉菜单，常规拾取在滚动时会失效。
**解决方案：**
1. **键盘模拟：** 使用“模拟按键”（如向下箭头 `Down`）逐个选中选项。
2. **XPath 自定义：** 如果元素在 DOM 中虽然不可见但存在，尝试自定义 XPath 获取。
3. **图像识别：** 结合图像识别点击进行辅助定位。
4. **滚动页面操作：** 增加滚动操作触发元素渲染，然后再执行抓取或点击。

---

### Q: 如何在流程中使用 AI 能力？

**A:** 

在使用 AI 原子能力之前，需要在部署服务端的时候配置对应的 AI 相关参数。

```yaml
# 大模型 URL 以及对应的 API_KEY（OpenAI 范式均可）
AICHAT_BASE_URL="https://api.deepseek.com/v1/"
AICHAT_API_KEY="sk-xxxxxxxxxxxxxxxxxxxxxxx"

# 讯飞云 OCR 鉴权方式（需要去官网获取）
XFYUN_APP_ID=dxxxxx38
XFYUN_API_SECRET=ZTFxxxxxxxxxxxxxxxxNDVm
XFYUN_API_KEY=c4xxxxxxxxxxxxxxxx8a7

# 云码验证码鉴权方式
JFBYM_ENDPOINT="http://api.jfbym.com/api/YmServer/customApi"
JFBYM_API_TOKEN="xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
```

> ⚠️ **重要：** 配置完后重启服务端，确保配置生效

---

### Q: 如何进行外部调用？如何使用 MCP？

**A:** 在开源版中创建或编辑流程，请使用桌面设计器。下面的 OpenAPI 说明适用于外部调用。开源版现有文档未提供通过内置 MCP 工具编辑设计器流程的入口。

关于外部调用，在官方版的 [使用文档](https://www.iflyrpa.com/docs/open-api/overview.html) 中有详细介绍和接口文档。

唯一需要注意的是，所有 URL 需要从官方版的域名改为自己部署服务器的域名。

```bash
# 官方版：
https://newapi.iflyrpa.com/api/rpa-openapi/workflows/get

# 开源版：
https://rpa.example.com/api/rpa-openapi/workflows/get
```

> 📌 **提醒：** 所有想要被外部调用的机器人需要在设计器中发版，然后在执行器中进行外部调用配置

### Q: 🆕 RPA 流程如何传递参数 (入参/出参)？

**A:** 

- **入参：** 在 RPA 流程设计中定义“流程参数”，外部调用时传入对应 Key-Value。
- **出参：** 通过 HTTP 请求节点或 Python 脚本返回 JSON 数据，后续节点可通过变量引用。

### Q: 🆕 主流程如何向组件传递参数？

**A:** 

1. 在组件中设置“输入参数”（或组件属性）。
2. 发布该组件。
3. 在主流程中重新拖入该组件，即可在右侧配置面板中为这些参数赋值。
> ⚠️ **注意：** 如果组件修改了参数，必须先发版，并在主流程中重新拖入才能生效使用新参数。

### Q: 🆕 组件元素名称在组件内是唯一的吗？组件之间有重复名称影响吗？

**A:** 元素名称在单个组件内是唯一的。不同组件之间的元素名称可以重复，互不影响。

### Q: 🆕 RPA 的网页元素定位（XPath）支持使用变量吗？

**A:** ✅ **支持！** 可以在 XPath 的路径字符串中使用变量或参数，以实现动态元素定位。

### Q: 🆕 网页元素拾取默认使用什么定位方式？如果页面结构变化导致绝对路径改变怎么办？

**A:** 

- 拾取元素时，如果元素有 ID，默认会锁定 ID（作为 XPath 的一部分）。
- 如果网页结构变动导致绝对路径变化，但 ID 没变，可以通过调整 ID 的勾选状态来适应。
- 如果 ID 变动或不稳定，可以考虑取消勾选 ID 属性，改用其他稳定的相对路径或属性进行定位，或者观察页面变动规律手动修改 XPath。

### Q: 依赖包下载失败怎么办？

**A:** 

国内网络环境可能导致连接 PyPI 官方源超时。

**✅ 解决方案：** 配置国内镜像源（如阿里云）。

```ini
# pip 配置示例
[global]
index-url = https://mirrors.aliyun.com/pypi/simple/
trusted-host = mirrors.aliyun.com
```

### Q: 🆕 内网环境（离线）如何安装第三方 Python 库（如 `ddddocr`）？

**A:** 
在无法连接外网的环境下，常规 `pip install` 或离线包可能因为环境差异失败。
**✅ 解决方案（底层注入）：**
1. 在外网准备好所需库的完整依赖文件。
2. 将依赖库文件直接复制集成到 RPA 客户端引擎的 `python_core` 基础环境中（例如 `<安装目录>/data/python_core/Lib/site-packages/`）。
3. 重置客户端的 `venv` 环境以触发环境重建并加载新库。

### Q: 🆕 可以在内网使用吗？

**A:** ✅ **可以！** 只要 RPA 客户端和服务端在同一内网环境下能正常通信即可。

### Q: 🆕 免费版/开源版有流程数量限制吗？

**A:** 开源版通常与个人版保持一致。如果没有特殊的云端账号绑定限制，通常没有严格的数量限制，具体以官方说明或 Release 说明为准。

### Q: 🆕 虚拟桌面运行失败 / 白屏 / 提示 "启用需先授权"？

**A:** 
1. **检查“远程桌面”开关（最常见原因）**: 
   - 即使是 Windows 专业版，默认也可能关闭了远程桌面功能。
   - **操作方法**: 进入 `设置` -> `系统` -> `远程桌面`，确保开关处于 **"开"** 的状态。
2. **系统要求**: 仅支持 Windows 8, Windows Server 2012 及更高版本。
   - ❌ **不支持 Windows Home (家庭版)**：家庭版缺失 RDP 组件。
3. **账户密码**: 
   - 确保当前 Windows 登录账户**设置了密码**。RDP 通常不允许空密码登录。
4. **权限设置**: 
   - 尝试以 **管理员身份** 运行 RPA 客户端。
5. **稳定性**: 该功能目前可能尚不稳定，建议优先在标准桌面环境下运行。

### Q: 🆕 AstronRPA 可以在子流程中添加注释吗？

**A:** 可以。在流程设计器中支持添加注释功能。

### Q: 🆕 星辰 RPA 有控制台吗？开源版开发的流程能被控制台统一调度吗？

**A:** 星辰 RPA 有控制台，但控制台目前**未开源**。开源版本中设计开发的流程目前只能在本地客户端执行，无法由控制台统一调度。

### Q: 🆕 Astron RPA 能操作微信 / 企业微信的界面元素吗？

**A:**
- 旧版微信（如 3.9）可以使用**元素识别**。
- 新版微信、新版企业微信只能使用**图像识别（CV）** 进行操作。

### Q: 🆕 Astron Agent 如何与 Astron RPA 集成？相比 browser-use 类工具有什么优势？

**A:** Astron Agent 可以调用在 Astron RPA 中编排好的 RPA 脚本。相比 browser-use 类的 MCP 工具，RPA 在准确性、执行效率、Token 消耗等方面都有明显优势。

### Q: 🆕 开源版 RPA 中 dify 流程的 URL 写死成官网了，如何改成自己的？LLM 怎么配置？

**A:**
- 开源版部分版本将 dify 流程的 URL 写死为官网地址。如需指向自部署服务，可进入 `openapi-service` 容器中修改对应的 Python 代码，将链接改为自己的地址（请以当前版本实际代码为准）。
- LLM 在服务端 `.env` 中配置（`AICHAT_BASE_URL`、`AICHAT_API_KEY`）。

### Q: 🆕 团队多人编辑同一个流程，怎么保证版本一致？有类似 Git 的合并吗？

**A:** 目前**没有 Git 式的分支合并**，但可以通过内置机制做到团队统一：

1. **工作流版本管理**：流程支持发布新版本、回滚到历史版本、发布时做差异比对，避免"每个人电脑上一个版本"。
2. **中心化分发**：把测试通过的稳定流程发布出去，团队成员统一从中心获取和执行，而不是互相拷贝本地文件。
3. **协作约定**：同一流程尽量避免多人同时改；较大流程建议拆成组件/子流程，按模块分工，降低冲突面。

### Q: 🆕 `route.exe` 等 Go 编译产物的源码在哪里？

**A:** 部分 Go 组件的源码位于 `dev` 分支，切换到该分支即可查看。如果在 `main` 分支没找到对应目录，请先确认当前分支。

---

## 🐛 故障排查

### Q: 如何收集问题诊断信息？

**A:** 

当遇到问题时，请查询服务端和引擎端日志：

```bash
# 1️⃣ 查询 Docker 日志
docker ps -a
docker logs [container_name] > logs.txt

# 2️⃣ 查询客户端日志
# 日志保存在：安装目录下\data\logs
# 如果软件安装在 C 盘：%APPDATA%\astron-rpa\logs
```

### Q: 启动报错、白屏或界面异常？

**A:** 

可能是缺少 `Microsoft Edge WebView2 Runtime` 或版本过低（常见于老旧系统或云桌面）。请尝试更新 WebView2 Runtime。

### Q: 🆕 邮件组件使用 imap4 接收邮件时报错（如 search 参数不匹配、unknown encoding utf-8 等）怎么办？

**A:** 这是由于特定邮件服务器交互和编码处理的兼容性问题。建议更新到最新版本的客户端，底层组件已修复编码解析与附件名正则提取空指针问题。在旧版本中遇到时可联系技术支持获取源码补丁。

### Q: 为什么保存附件时提示文件名或保存路径不安全？

**A:** 附件保存仅接受所选目录内的普通文件名。包含路径、盘符、Windows 保留名称或非法字符的名称会被拒绝，包括 `file.txt:stream` 这样的数据流名称；目标文件不能是符号链接，也不能解析到保存目录之外。请使用合法文件名和普通目标文件；合法附件仍会覆盖目录内的同名文件。未开启“保存附件”时，仅返回附件名称，不写文件，也不执行此文件名校验。

### Q: 🆕 Excel 自动化执行“复制单元格”等操作时，为什么会异常自动打开新的空白工作簿？

**A:** 可能是底层调度机制导致的实例冲突。在最新的版本中，已优化了 `application.py`，优先接管已存在的 Excel 实例并默认禁用警告弹窗。请确保升级到最新版客户端。

### Q: 🆕 网页元素拾取功能频频失效或导致浏览器闪退？

**A:** 

如果在拾取元素时发生闪退或完全失效，可能是由于系统中运行的其他应用（例如“豆包”客户端）也尝试接管浏览器环境，造成双重冲突。
**解决方案：** 尝试关闭可能的干扰应用，调整配置后重启 RPA 客户端及浏览器。

### Q: 构建或启动提示 "Python复制失败"？

**A:** 

1. **路径问题：** 确保项目路径不包含中文或特殊字符。
2. **权限问题：** 尝试以管理员身份运行。

### Q: 如何读取桌面输入框，按条件修改其中的文字？

**A:** 用「打开窗口」输出的窗口句柄定位目标窗口，再捕获目标输入框。选择能读取该控件文本的元素或桌面自动化指令，将输出保存到一个流程变量，例如 `current_name`。先运行到读取步骤并用日志检查变量值，再把条件表达式的结果交给目标输入框的写入指令。

```python
"示例乙" if "示例甲" in current_name else current_name
```

窗口句柄用来定位窗口。字符串包含判断使用读取控件得到的文本。读取结果为空时，先检查捕获的控件和指令的输出日志，再执行写入。

### Q: Excel/WPS 自动化报错 "未检测到注册表信息"？

**A:**

1. **权限问题：** 尝试以管理员身份运行客户端（或取消管理员身份），有时权限不匹配会导致无法读取注册表。
2. **安装问题：** 确保 Office/WPS 安装完整且未损坏。

### Q: 报错 "send uuid empty" 或端口异常？

**A:**

- **send uuid empty:** 通常是客户端与服务端版本不一致，或连接未建立。请更新到最新版本并重启客户端。
- **端口问题:** 端口 `13160`/`13159` 是 RPA 内部调度服务端口，请确保未被防火墙拦截或占用。

### Q: 客户端程序一直在死循环或报错？

**A:** 检查 `data/logs/picker` 或 `robot-service` 的日志。有时需要清理本地缓存数据（删除 `data` 目录）后重试。

### Q: 🆕 客户端「设置 → 插件安装」页面显示空白？

**A:** 这是已知 BUG。可手动安装浏览器插件，插件目录位于：

```
C:\Users\{用户名}\AppData\Roaming\astron-rpa\python_core\Lib\site-packages\astronverse\browser_plugin\plugins
```

### Q: 服务端 Redis 容器一直重启？

**A:** 
可能是镜像中的启动脚本兼容性问题（如缺少 bash）。
**解决方案：** 
1. 尝试将启动命令中的 `bash` 改为 `sh`。
2. 或者拉取最新的 `latest` 镜像，通常已修复此问题。

### Q: 高级定时表达式怎么填？能每天 18:00 自动关闭任务吗？

**A:** 高级定时控制任务何时启动。按 `分钟 小时 日 月 星期` 输入五项，例如 `0 9 * * mon-fri` 表示周一至周五 09:00 启动。星期建议用 `mon` 至 `sun`，底层 APScheduler 的数字 `0` 表示周一。不要在开头加秒。

「关闭任务时间」填写一个具体日期和时间。比如填入 12 月 31 日 18:00，计划到此截止。若只希望每天 09:00 到 17:00 整点启动，可用 `0 9-17 * * *`。已经开始的流程需要单独处理停止逻辑。先用只写日志的流程核对触发时间。

[查看调度实现](engine/servers/astronverse-trigger/src/astronverse/trigger/tasks/scheduled_task.py)

### Q: 向应用市场部署或推送版本时提示「未找到创建者姓名」，怎么办？

**A:** 使用 Casdoor 的自部署环境先核对服务端版本。[v1.1.9](https://github.com/iflytek/astron-rpa/releases/tag/v1.1.9) 包含[市场用户查询修复](https://github.com/iflytek/astron-rpa/pull/960)。请管理员确认运行中的后端包含修复，单独更新桌面客户端无法更新服务端。

重试前先检查市场中是否已出现目标版本，避免重复推送。若仍失败，请提供操作时间、服务端版本、认证方式及相应请求的脱敏错误日志。

### Q: 🆕 计划任务（定时任务）到点没有触发怎么办？

**A:** 先区分是"任务没触发"还是"触发了但执行失败"，两者日志表现不同。

**1. 收集日志**（这是定位的前提）：
```bash
# 压缩以下目录后提供给支持人员
%APPDATA%\astron-rpa\logs
```

**2. 常见原因：调度宽限期过短**
定时任务基于 APScheduler 的 cron 触发器执行，默认的错过容忍时间很短（约 1 秒）。当机器负载高、休眠唤醒或时间片被抢占导致错过这个窗口时，这一次调度会被判定为 misfire 而跳过，因此表现为"前几天都正常，某天夜里没跑"。

**3. 可以先尝试的缓解手段：**
- 改用**高级 cron 表达式**配置触发时间，表达能力更强也更稳定；
- 避开整点、整分的系统高负载时段，错开多个任务的触发时间；
- 确认执行时段内机器没有锁屏、休眠或关闭客户端；
- 多个计划任务时，先确认是全部不触发还是只有某一个不触发，这能快速区分是调度器问题还是单任务配置问题。

**4. 反馈方式**：附上日志、计划任务的配置截图，以及"哪几次没触发、哪几次正常"的时间点，便于定位。

---

### Q: 🆕 客户端登录报 502，或提示 `timeout of 20000ms exceeded`？

**A:** 这类报错通常说明客户端连不上服务端的认证服务（Casdoor）。请按以下顺序排查：

1. **`CASDOOR_EXTERNAL_ENDPOINT` 是否为客户端可访问的地址**：`.env` 中的地址必须是客户端所在机器能访问到的服务器 IP 或域名，不能填写 `127.0.0.1`、`localhost` 或容器内部地址。配置示例见上文「为什么软件打开卡在加载？」。
2. **服务是否仍在初始化**：刚启动时 Casdoor 等容器可能尚未就绪，稍等片刻后重启客户端再试。
3. **端口是否放通**：确认防火墙 / 安全组放通了网关与 Casdoor 的对外端口（端口以 `CASDOOR_EXTERNAL_ENDPOINT` 和网关配置为准）。
4. **是否从旧版 HTTP 部署升级**：当前默认部署通过 HTTPS 暴露网关和 Casdoor，不再把 Casdoor 的 `8000` 端口直接映射到公网。旧的 `http://<IP>:8000` 地址需要改为新的 HTTPS 地址，或按 [HTTPS 部署说明](docker/HTTPS_DEPLOYMENT.md) 显式使用 `legacy-http` 兼容模式。

修改 `.env` 后需要重新执行 `docker compose up -d` 使配置生效，并用 `docker compose logs -f` 查看 Casdoor 与网关容器是否报错。

---

## 📞 获取帮助

### 🌐 官方渠道

| 渠道 | 链接 | 响应时间 |
|------|------|---------|
| 🐙 GitHub Issues | [提交问题](https://github.com/iflytek/astron-rpa/issues) | 24-48 小时 |
| 💬 Discussions | [讨论区](https://github.com/iflytek/astron-rpa/discussions) | 一周内 |

### 📚 常用资源

- 🏠 [项目主页](https://github.com/iflytek/astron-rpa)
- 📖 [项目介绍](./README.zh.md)
- 📝 [完整安装指南](./BUILD_GUIDE.zh.md)
- 🐳 [Docker 部署指南](./docker/QUICK_START.md)
- 👨‍💻 [使用指南](https://www.iflyrpa.com/docs)

---

## 🔄 更新历史

| 版本 | 日期 | 更新内容 |
|------|------|---------|
| v1.0 | 2025-11-26 | 初始版本发布 |
| v1.1 | TBD | 将添加更多常见问题 |
| v1.1.5 | 2026-01-29 | 架构迁移至 Electron；新增 Computer Use Agent；支持数据表格；Excel V2 组件；开源版与 SaaS 版打平 |

---

> ⏰ **最后更新：** 2026-02-01  
> 👤 **维护者：** DoctorBruce  
> 📜 **许可证：** Apache-2.0

