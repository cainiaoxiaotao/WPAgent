# knowledge Capability

## 状态

**占位目录，不接入运行逻辑。**

## 预计职责

封装知识库管理相关能力：

- 知识库查询（按 topic）
- 知识库搜索（按关键词）
- 知识库索引列出
- 经验写入
- 用户自定义知识管理（添加/列出/删除）
- 知识文件读写与路径解析

## 预计依赖

- `knowledge/` 目录下的所有 .md 文件
- `knowledge/experience/` 运行时积累的经验

## 预计对应 @tool

- `query_knowledge`
- `search_knowledge`
- `list_knowledge`
- `write_experience`
- `user_add_knowledge`
- `list_user_knowledge`
- `delete_user_knowledge`
