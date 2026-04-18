# DeepSeek 分享链接转 Markdown

本仓库提供了一个实用工具,可以将 DeepSeek 公开分享链接转换为 Markdown 对话记录,并保存到 `docs/` 目录下。

## 工作流程

1. 从 DeepSeek 分享链接 URL 中解析分享 ID。
2. 从 DeepSeek 的公开分享内容 API 请求获取分享数据。
3. 保留可见的 `REQUEST`(请求) 和 `RESPONSE`(回复) 片段,默认跳过内部 `THINK`(思考) 片段。
4. 将对话渲染为 Markdown 对话记录,并保存到 `docs/deepseek-share-<share-id>.md`。

### 使用方法

```bash
python deepseek_share_to_md.py https://chat.deepseek.com/share/<share-id>
```

默认情况下,脚本会将内容保存到 `docs/deepseek-share-<share-id>.md`,并打印保存路径。

你也可以指定自定义输出路径:

```bash
python deepseek_share_to_md.py <share-id> -o docs/my-share.md
```

如果你的环境中 `HTTP_PROXY` 或 `HTTPS_PROXY` 设置不可用,可以忽略代理:

```bash
python deepseek_share_to_md.py https://chat.deepseek.com/share/<share-id> --no-proxy
```
