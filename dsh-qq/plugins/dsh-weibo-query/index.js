import { defineTool } from "@deepseek-ai/dsh-tools";

export const name = "dsh-weibo-query";
export const inject = ["tools", "systemPrompt"];

function baseUrl() {
  return String(process.env.WEIBO_NOTIFY_API_URL || "http://weibo-notify:18788").replace(/\/+$/, "");
}

export function apply(ctx) {
  ctx.systemPrompt.context({
    name: "weibo-query:guide",
    order: 84,
    text: "【微博超话签到查询】当群友或私聊询问微博签到/超话签到情况、今天有没有签、成功或失败明细、连续签到天数、账号登录是否失效时，先调用 weibo_checkin_query 工具查真实记录（在 QQ 对话时顺手把上下文里 OneBot message source 的 group_id 和 user_id 分别传给 caller_group_id 和 caller_user_id），拿到结果后按你当前人设用简洁自然的口语回复，不要瞎编，也不要照搬一大段冰冷日志。"
  });

  ctx.tools.register(defineTool({
    name: "weibo_checkin_query",
    description: "查询微博超话签到的真实记录、今日签到状态、失败明细、连签天数与登录状态。action 可选：overview（总览）、account（查某个账号）、failures（查失败与登录失效）、streaks（查连签统计）、history（查历史记录）。",
    parameters: {
      action: {
        type: "string",
        description: "overview | account | failures | streaks | history（默认 overview）"
      },
      account: {
        type: "string",
        description: "可选：按微博账号昵称关键字筛选"
      },
      limit: {
        type: "integer",
        description: "可选：返回记录条数，1-30，默认 10"
      },
      caller_group_id: {
        type: "string",
        description: "可选：当前 QQ 群号（用于权限校验）"
      },
      caller_user_id: {
        type: "string",
        description: "可选：当前提问者的 QQ 号（用于权限校验）"
      }
    },
    output: {
      schema: { type: "string" },
      render: (_args, value) => [{ type: "text", text: value }]
    },
    execute: async (args) => {
      const params = new URLSearchParams();
      params.set("action", String(args.action || "overview").trim() || "overview");
      if (args.account) params.set("account", String(args.account).trim());
      if (args.limit !== undefined && args.limit !== null) params.set("limit", String(args.limit));
      if (args.caller_group_id) params.set("caller_group_id", String(args.caller_group_id).trim());
      if (args.caller_user_id) params.set("caller_user_id", String(args.caller_user_id).trim());

      const url = `${baseUrl()}/api/ai/query?${params.toString()}`;
      try {
        const res = await fetch(url, { signal: AbortSignal.timeout(8000) });
        const data = await res.json().catch(() => ({}));
        if (typeof data.summary === "string" && data.summary.trim() !== "") {
          return data.summary;
        }
        if (!res.ok) {
          return `查询微博签到失败（HTTP ${res.status}）`;
        }
        return JSON.stringify(data);
      } catch (err) {
        return `暂时连不上微博签到查询服务（${String(err)}），请稍后再试或检查 weibo-notify 容器状态。`;
      }
    }
  }));
}
