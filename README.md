sec7-api-gateway-quota
======================

迁移说明（API 网关配额账本 v2）——迁移窗口内发现：限额 0 的计划被接受，默认计划名不存在也能加载；窗口桶按向上取整，59 秒与 60 秒落进同一桶；预占固定按 1 计费而忽略计划单价；恰好用满额度的请求被拒；同一幂等键重复预占会重复扣减；提交两次会把已用翻倍；已提交的预占还能退款；可用额度没有扣掉在途预占。契约：计划必须有正整数 limit、正整数 window 和非负整数 cost，default_plan 必须存在于计划表；窗口桶按 floor(timestamp/window) 计算；预占按计划 cost 扣减预留，可用额为 limit 减已用减预留，cost 大于可用额才拒绝，恰好相等允许；幂等键已存在时返回原预占且不重复扣减；提交只允许把 reserved 转 used 一次，重复提交无副作用；退款只对仍处于 reserved 的预占生效，已提交额度不受影响；用量报告同时给出 limit、used、reserved、available，available 等于 limit 减 used 减 reserved。流水线 idle→planned→reserved→settled→reported 逐级推进，重复或跳级拒绝；中止恢复上一检查点。不变量：同一幂等键最多扣减一次；重复提交与重复退款不改变账本；窗口移动不回溯旧桶。

## 字段表

| 字段 | 取值 |
| --- | --- |
| 所属领域 | 安全 |
| 子方向 | 漏洞检测与攻防 |
| 任务类型 | Bugfix |
| 语言/框架 | Python 3, pytest |
| 环境可复现等级 | 无外部依赖 |