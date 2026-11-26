# 第三方数据与代码

## FastAPI 官方模板

后端账号基础参考并改编 [fastapi/full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template)。

- 参考提交：`77e550a73bb49dd2967622c5ed11bf7a49603c93`。
- 采用部分：`backend/app/core/security.py` 的 Argon2 密码哈希及 PyJWT access token 基础写法。
- 调整：使用 Tortoise/MySQL 数据层，增加可撤销会话、刷新令牌轮换、用途隔离和单次邮箱操作令牌；业务模块自行实现。
- 未复制该模板的 React 前端、PostgreSQL/SQLModel 数据层或完整应用。
- MIT 完整许可随 Python 包保存于 `src/peabean/api/FASTAPI_TEMPLATE_LICENSE.txt`。

## 色卡

本项目的 MARD 221 屏幕参考色值取自 [HansBug/pindou-color-data](https://github.com/HansBug/pindou-color-data)。

- 固定提交：`178dafbc9e77d3de556550dbd058270200129186`
- 来源文件：`mard-221-alfonse-doudou/colors.json`
- 原文件 SHA-256：`556a7e0098c0055bde47f78d430cc7d36cb3788c235f0238e6a610f64a46b0bf`
- 处理：保留色号与 RGB/HEX，并添加本地来源元数据；未将其他来源混入。
- 色卡没有提供颜色名称的条目保持空字符串，不编造名称。
- 色值为社区整理的屏幕参考值，非实物测量，不保证与实物或不同批次一致。

数据采用 MIT 许可，完整许可也随 Python 包存放在 `src/peabean/data/PALETTE_LICENSE.txt`：

```text
MIT License

Copyright (c) 2026 HansBug

Permission is hereby granted, free of charge, to any person obtaining a copy
of this data and associated documentation files (the "Data"), to deal
in the Data without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Data, and to permit persons to whom the Data is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Data.

THE DATA IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE DATA OR THE USE OR OTHER DEALINGS IN THE
DATA.
```
