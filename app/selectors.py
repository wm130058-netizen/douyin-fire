from __future__ import annotations

"""
Douyin Web IM DOM selectors.
Adapted from unmev/douyin-auto-fire with multi-candidate fallbacks for easy maintenance.
"""

DOUYIN_HOME_URL = "https://www.douyin.com/"
DOUYIN_CHAT_URL = "https://www.douyin.com/chat"

# Login state markers
LOGIN_MARKERS = (
    "text=私信",
    'input[placeholder*="搜索"]',
    '[role="textbox"][placeholder*="搜索"]',
)

LOGIN_REQUIRED_MARKERS = (
    "text=扫码登录",
    "text=验证码登录",
    "text=登录后",
    "text=立即登录",
)

RISK_MARKERS = (
    "text=安全验证",
    "text=完成验证",
    "text=验证身份",
    "text=请完成拼图",
    "text=拖动滑块",
    '[id*="captcha"]',
    '[class*="captcha"]',
)

# Search box in chat sidebar
SEARCH_INPUTS = (
    'input[placeholder*="搜索"]',
    'input[placeholder="搜索"]',
    '[role="textbox"][placeholder*="搜索"]',
    'input[aria-label*="搜索"]',
    '[role="textbox"][aria-label*="搜索"]',
)

# Search panel result items and chat list rows
SEARCH_ITEM_BOXES = (
    '[class*="SearchPanelitembox"]',
    '[class*="SearchPanelitem-box"]',
    '[class*="SearchPanelitem_box"]',
)

SEARCH_ITEM_NAMES = (
    '[class*="SearchPanelitemtitle"]',
    '[class*="SearchPanelitemTitle"]',
    '[class*="SearchPanelitem_title"]',
    '[class*="SearchPanelitem-title"]',
    '[class*="SearchPanelitemname"]',
    '[class*="SearchPanelitemName"]',
    '[class*="SearchPanelitem_name"]',
    '[class*="SearchPanelitem-name"]',
)

SEARCH_ITEM_CHAT_BTN = '[class*="SearchPanelitemchat_btn"]'

CONVERSATION_ROWS = (
    '[data-e2e="conversation-item"]',
    '[class*="conversationConversationItem"]',
    '[class*="conversation-item"]',
    '[class*="ConversationItem"]',
)

CONVERSATION_TITLES = (
    '[class*="conversationConversationItemtitle"]',
    '[class*="ConversationItemtitle"]',
    '[class*="ConversationItemTitle"]',
    '[class*="conversation-item-title"]',
    '[class*="conversation-item-Title"]',
)

# Right panel header & chat area
CHAT_PANEL_HEADERS = (
    '[class*="RightPanelHeader"]',
    '[class*="chatHeader"]',
    '[class*="ChatHeader"]',
)

CHAT_HEADER_TITLES = (
    '[class*="RightPanelHeadertitle"]',
    '[class*="RightPanelHeaderTitle"]',
    '[class*="RightPanelHeader_title"]',
    '[class*="RightPanelHeader-title"]',
    '[class*="chatHeadertitle"]',
    '[class*="ChatHeaderTitle"]',
    '[class*="chatHeader_title"]',
    '[class*="ChatHeader-title"]',
    '[class*="name"]',
    '[class*="Name"]',
    '[class*="nickname"]',
    '[class*="Nickname"]',
)

# Message list & bubbles
MESSAGE_LIST_CONTAINERS = (
    ".messageMessageListlist",
    '[class*="messageMessageList"]',
    '[class*="MessageList"]',
)

MESSAGE_BOX_SELECTORS = (
    ".messageMessageBoxmessageBox",
    '[class*="messageMessageBox"]',
    '[class*="MessageBox"]',
)

MESSAGE_CONTENT_SELECTORS = (
    '[data-e2e="msg-item-content"]',
    '[class*="messageMessageBoxcontentBox"]',
    '[class*="contentBox"]',
)

FROM_ME_MARKER_SELECTORS = (
    ".messageMessageBoxcontentBox.messageMessageBoxisFromMe",
    '[class*="isFromMe"]',
    '[class*="is-from-me"]',
    '[class*="fromMe"]',
)

TIME_SEPARATOR_SELECTORS = (
    '[class*="messageTime"]',
    '[class*="MessageTime"]',
    '[class*="timeTip"]',
    '[class*="TimeTip"]',
    '[class*="msgTime"]',
    '[class*="MessageListtime"]',
)

LATEST_OUTGOING_MESSAGE = (
    '.messageMessageListlist [data-index="0"] '
    '.messageMessageBoxmessageBox:has(.messageMessageBoxcontentBox.messageMessageBoxisFromMe)'
)

MESSAGE_CONFIRM_ANCHOR = "data-douyin-sender-anchor"

# Composer & send controls
MESSAGE_INPUTS = (
    '[data-contents="true"]',
    '.DraftEditor-editor [contenteditable="true"]',
    '.DraftEditor-root [contenteditable="true"]',
    '[contenteditable="true"][data-placeholder*="发送消息"]',
    '[contenteditable="true"][aria-label*="消息"]',
    '[contenteditable="true"]',
    'textarea[placeholder*="消息"]',
)

SEND_BUTTONS = (
    '[class*="messageMsgInputpublishBtn"]',
    ".e2e-send-msg-bt",
    'button[aria-label*="发送"]',
    '[role="button"][aria-label*="发送"]',
)

# Send status indicators
SEND_FAILURE_MARKERS = (
    "text=发送失败",
    '[aria-label*="重试"]',
    '[title*="重试"]',
    '[class*="sendFailed"]',
    '[class*="SendFailed"]',
    '[class*="ContentSideSendStatusretry"]',
    '[class*="SendStatusretry"]',
)

SEND_PENDING_MARKERS = (
    ".semi-spin",
    '[class*="im-saas-message-spin"]',
    '[data-icon="spin"]',
)

# Emoji / sticker panel (optional for native sticker support)
STICKER_BUTTONS = (
    "svg.messageMsgInputiconAction",
    'button[aria-label*="表情"]',
    '[role="button"][aria-label*="表情"]',
    '[title*="表情"]',
)

STICKER_PANELS = (
    ".componentsemojiemojiPanel",
    '[class*="emojiPanel"]',
    '[role="dialog"]',
    '[class*="sticker"]',
)
