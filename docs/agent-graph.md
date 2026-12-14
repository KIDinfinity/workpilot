# Agent 流程图

> 由 `build_graph().get_graph().draw_mermaid()` 生成，图结构变更后需重新生成。

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	summarize(summarize)
	recall(recall)
	plan(plan)
	act(act)
	tools(tools)
	decide(decide)
	synthesize(synthesize)
	remember(remember)
	__end__([<p>__end__</p>]):::last
	__start__ --> summarize;
	act --> tools;
	decide -. &nbsp;continue&nbsp; .-> act;
	decide -. &nbsp;replan&nbsp; .-> plan;
	decide -. &nbsp;finish&nbsp; .-> synthesize;
	plan --> act;
	recall --> plan;
	summarize --> recall;
	synthesize --> remember;
	tools --> decide;
	remember --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```
