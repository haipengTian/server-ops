from typing import Literal

from maibot_sdk import Field, PluginConfigBase


class PluginSettings(PluginConfigBase):
    __ui_label__ = "插件"
    enabled: bool = Field(default=True, description="启用微博签到推送插件")
    config_version: str = "1.0.0"


class WebhookSettings(PluginConfigBase):
    __ui_label__ = "Webhook 接收服务"
    host: str = Field(
        default="0.0.0.0",
        description="容器内监听地址；建议保持 0.0.0.0 以接收同机 Docker 内网 weibo-checkin 推送",
    )
    port: int = Field(
        default=18788,
        ge=1024,
        le=65535,
        description="容器内监听端口（默认 18788，对应 docker compose 内部网络端口）",
    )
    secret: str = Field(
        default="",
        repr=False,
        description="Webhook 访问密钥；留空将拒绝所有外部推送请求。设置后填入微博面板「企业微信 Webhook」URL 的 ?token= 参数中",
        json_schema_extra={"input_type": "password", "label": "Webhook 密钥"},
    )


class FormatSettings(PluginConfigBase):
    __ui_label__ = "消息排版"
    style: Literal["card", "compact"] = Field(
        default="card",
        description="QQ 消息排版风格：card（精致卡片分隔风）或 compact（简洁紧凑风）",
    )
    panel_url: str = Field(
        default="https://wb.thpvip.xyz",
        description="微博签到面板访问地址，在登录失效或签到失败提示中展示",
    )
    sync_to_maisaka_history: bool = Field(
        default=False,
        description="是否把推送消息同步写入麦麦对话上下文（默认关闭，避免系统通知干扰正常聊天）",
    )


class DefaultTargetsSettings(PluginConfigBase):
    __ui_label__ = "默认兜底目标（可选）"
    checkin_success_targets: str = Field(
        default="",
        description="默认签到成功接收目标，逗号分隔，如 group:123456789, private:987654321；更精细的按账号配置请在侧边栏「微博签到推送」页面添加规则",
    )
    checkin_failed_targets: str = Field(
        default="",
        description="默认签到失败接收目标，格式同上（group:群号 / private:QQ号）",
    )
    login_expired_targets: str = Field(
        default="",
        description="默认登录过期或异常接收目标，格式同上（常用于私聊提醒管理员）",
    )
    login_ok_targets: str = Field(
        default="",
        description="默认例行登录检测正常或自动重登成功接收目标，留空则不推送",
    )
    test_targets: str = Field(
        default="",
        description="默认测试推送接收目标；如留空，测试推送会使用所有已启用规则中匹配 test/all 的目标",
    )


class WeiboNotifyConfig(PluginConfigBase):
    plugin: PluginSettings = Field(default_factory=PluginSettings)
    webhook: WebhookSettings = Field(default_factory=WebhookSettings)
    format: FormatSettings = Field(default_factory=FormatSettings)
    defaults: DefaultTargetsSettings = Field(default_factory=DefaultTargetsSettings)
