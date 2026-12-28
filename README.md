# Blender 5.1 MCP Bridge

一个本地 MCP 桥接项目：通过 Blender 插件在本机启动受限的 TCP 服务，再由 Python MCP Server 将 Blender 操作暴露为 MCP tools。

> 目标：让支持本地 MCP 的客户端通过自然语言调用 Blender。此仓库提供桥接服务和 Blender 插件；ChatGPT 网页端不能仅凭 GitHub 仓库地址直接访问你电脑的 localhost。需要一个运行在本机、支持 MCP 的客户端/桌面宿主，并按该宿主的配置方式添加下面的 stdio MCP server。

## 架构

```
MCP Client (本机)
    | stdio / MCP
    v
mcp_server.py
    | TCP 127.0.0.1:9876 (JSON lines)
    v
Blender Add-on (Blender 主线程执行 bpy 操作)
    v
Blender 5.1 Scene
```

服务只监听回环地址 `127.0.0.1`，不暴露到局域网或公网。不要把端口转发到公网。

## 功能

- 查询场景物体
- 创建立方体、球体、圆柱体、圆锥体、平面和圆环
- 设置物体位置、旋转、缩放
- 删除指定物体
- 创建 3D 文本
- 保存当前 .blend 文件

所有删除操作都要求传入明确的物体名称；不会清空整个场景。

## 1. 安装 Blender 插件

1. 下载本仓库 ZIP，解压。
2. 打开 Blender 5.1。
3. 进入 **Edit → Preferences → Add-ons → Install from Disk**。
4. 选择 `blender_addon/blender_mcp_bridge.py`。
5. 勾选启用插件。插件注册后会自动监听 `127.0.0.1:9876`。
6. 在 Blender 的系统控制台查看启动信息；Windows 可通过 **Window → Toggle System Console** 打开控制台。

如果端口被占用，请关闭占用程序后重启 Blender。默认端口为 9876。

## 2. 安装 MCP Server

建议使用 Python 3.10 或更新版本。

Windows PowerShell：

```powershell
cd path\to\blender-mcp-bridge
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python mcp_server.py
```

MCP Server 通过标准输入/输出与 MCP 客户端通信。不要在 server.py 中添加普通 print 调试输出；MCP stdio 协议需要保持 stdout 干净。

## 3. 配置本机 MCP 客户端

在支持 **本地 stdio MCP server** 的客户端中添加一个服务器：

- Name: `Blender 5.1`
- Command: Windows Python 虚拟环境的 python.exe 完整路径
- Arguments: 仓库目录下 `mcp_server.py` 的完整路径
- Working directory: 仓库根目录（如客户端支持）

示例（路径请替换为你的实际路径）：

```json
{
  "mcpServers": {
    "blender-5-1": {
      "command": "C:\\path\\to\\blender-mcp-bridge\\.venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\blender-mcp-bridge\\mcp_server.py"]
    }
  }
}
```

不同客户端的配置文件位置不同，请以该客户端的 MCP 文档为准。若使用 ChatGPT 网页端，GitHub 连接器不会自动把本地 stdio 服务变成可访问的 MCP 服务；需要支持本地 MCP 的桌面宿主或受控的远程部署方案。

## 4. 测试

1. 启动 Blender 并启用插件。
2. 在 MCP 客户端连接此 server。
3. 调用 `blender_status` 查看连接状态。
4. 调用 `blender_create_object`，例如：
   - `object_type=cube`
   - `name=TestCube`
   - `location=[0, 0, 1]`
5. 调用 `blender_list_objects` 确认物体已创建。

## 可用 MCP 工具

| Tool | 作用 |
|---|---|
| `blender_status` | 检查 Blender 桥接连接 |
| `blender_list_objects` | 列出场景物体 |
| `blender_create_object` | 创建基础网格物体 |
| `blender_set_transform` | 设置位置/旋转/缩放 |
| `blender_delete_object` | 删除指定物体 |
| `blender_create_text` | 创建 3D 文字 |
| `blender_save` | 保存当前 .blend 文件 |

## 安全说明

- TCP 服务仅绑定 `127.0.0.1`。
- 不实现任意 Python 代码执行工具。
- 删除操作只针对传入名称的单个物体。
- 保存文件需要传入明确的绝对路径。
- 不要将服务端口暴露到公网，也不要把账号令牌、密码或密钥提交到仓库。

## 故障排查

- **Connection refused**：确认 Blender 插件已启用，并检查 Blender 控制台是否显示监听 9876。
- **Address already in use**：检查是否已有另一个 Blender 实例或旧进程占用端口。
- **找不到 MCP tools**：确认 MCP 客户端启动命令和 Python 路径正确，并重启 MCP 客户端。
- **操作没有反映到场景**：确认 Blender 没有处于模态对话框/阻塞状态，并检查系统控制台错误。

## License

MIT
