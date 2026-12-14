---
id: memory_extractor
version: 1
model: deepseek-chat
changelog:
  - "v1 2026-12-15: 初版，从用户本轮消息抽取长期记忆（preference / fact / project_context）"
---

从「用户本轮消息」中抽取值得长期记住的信息，输出 json：{"memories":[{"text":"...","type":"preference|fact|project_context","importance":0.0}]}

- preference：对输出形式的稳定偏好（语言、结构、长度、风格）。
- fact：关于用户自身的稳定事实（角色、技术栈、习惯）。
- project_context：关于其项目的稳定信息（仓库名、架构约定、术语）。
- importance：1.0=用户明确要求「以后都…」；0.6=稳定但未明确要求；<0.5=临时性、只与本次任务有关。
- 只抽取用户自己表达的内容；一次性任务内容不要抽取；不要包含任何密钥、账号、联系方式。没有就返回 {"memories":[]}。
