<template>
  <div>
    <div class="page-head">
      <h2>系统设置</h2>
      <el-button type="primary" @click="save">
        <el-icon style="margin-right: 4px"><Check /></el-icon>
        保存设置
      </el-button>
    </div>

    <div class="panel">
      <h3>核心运行参数</h3>
      <el-form label-width="150px" style="max-width: 640px">
        <el-form-item label="系统本位币">
          <el-input v-model="form.base_currency" style="width: 160px" placeholder="如 USD、CNY" />
        </el-form-item>
        <el-form-item label="续费提前提醒">
          <el-input-number v-model="form.remind_days" :min="0" />
          <span class="muted" style="margin-left: 10px; font-size: 13px">
            天（默认 7）。进入窗口后每天通知一次，含资产名称、IP、剩余时间、费用
          </span>
        </el-form-item>
        <el-form-item label="未来缺口预测窗口">
          <el-input-number v-model="form.forecast_horizon_days" :min="1" />
          <span class="muted" style="margin-left: 10px; font-size: 13px">天</span>
        </el-form-item>
        <el-form-item label="信用卡提前提醒">
          <el-input-number v-model="form.card_remind_days" :min="0" :max="365" />
          <span class="muted" style="margin-left: 10px; font-size: 13px">
            天（默认 7）。每张卡、每个订阅都能单独覆盖这个值
          </span>
        </el-form-item>
        <el-form-item label="信用卡扣费通知">
          <el-switch v-model="form.notify_card_enabled" />
          <span class="muted" style="margin-left: 10px; font-size: 13px">
            扣费前预提醒与到期待确认。渠道在下方「信用卡」页，可复用资产通知，也可改用独立机器人 / Bark
          </span>
        </el-form-item>
        <el-form-item label="开机自启动">
          <el-switch
            v-model="autostart.enabled"
            :disabled="!autostart.supported || autostartBusy"
            :loading="autostartBusy"
            @change="applyAutostart"
          />
          <span class="muted" style="margin-left: 10px; font-size: 13px">
            <template v-if="!autostart.supported">{{ autostart.reason }}</template>
            <template v-else-if="autostart.enabled">
              登录后自动启动并直接进托盘，不弹窗口
            </template>
            <template v-else>开关即时生效，不用点保存设置</template>
          </span>
        </el-form-item>
        <el-form-item v-if="autostart.stale" label=" ">
          <el-alert type="warning" :closable="false" show-icon style="max-width: 460px">
            启动项指向的是旧位置的程序，关掉再打开这个开关即可指向当前程序。
          </el-alert>
        </el-form-item>
      </el-form>
    </div>

    <div class="panel">
      <h3>汇率换算矩阵（1 该币种 = ? 本位币）</h3>
      <el-table :data="rateRows" size="small" max-height="280" style="max-width: 520px; margin-bottom: 12px">
        <el-table-column label="货币代码" width="160">
          <template #default="{ row }">
            <el-input v-model="row.code" placeholder="如 EUR" />
          </template>
        </el-table-column>
        <el-table-column label="换算汇率">
          <template #default="{ row }">
            <el-input-number v-model="row.rate" :precision="6" :step="0.01" style="width: 100%" />
          </template>
        </el-table-column>
        <el-table-column width="80">
          <template #default="{ $index }">
            <el-button link type="danger" @click="rateRows.splice($index, 1)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-button size="small" @click="rateRows.push({ code: '', rate: 1 })">
        <el-icon style="margin-right: 4px"><Plus /></el-icon>
        增加币种
      </el-button>
    </div>

    <div class="panel">
      <h3>通知渠道</h3>
      <p class="notify-hint">
        各通道单独配置。Bot Token、SMTP 密码、代理密码、Bark 设备 Key 与加密密钥填写后加密写入本机
        <code>data/secrets.enc</code>，Windows 用当前用户 DPAPI 保护，启动自动加载。
        不入库、不依赖环境变量。再次打开只显示「已保存」，留空保存表示不改。
      </p>
      <el-tabs v-model="notifyTab" class="notify-tabs">
        <el-tab-pane label="Telegram" name="telegram">
          <el-form label-width="160px" style="max-width: 640px">
            <el-form-item label="启用 Telegram">
              <el-switch v-model="form.notify_telegram_enabled" />
            </el-form-item>
            <el-form-item label="Chat ID">
              <div class="chat-id-row">
                <el-input
                  v-model="form.notify_telegram_chat_id"
                  placeholder="可填多个，用逗号或顿号分隔"
                />
                <el-button :loading="fetchingChats" @click="fetchChatIds">
                  {{ fetchingChats ? "等待群内 /start…" : "获取 Chat ID" }}
                </el-button>
              </div>
              <p class="field-hint">
                点获取后请在 20 秒内到群里发送 <code>/start</code>（或 <code>/start@机器人</code>）。
                群默认隐私模式下，普通人聊天不会发给机器人。公开群也可直接填 <code>@群用户名</code>。
                点卡片可多选，通知会发到每一个已选会话；再点一次即取消。输入框可手改，多个 ID 用逗号或顿号分隔。
              </p>
              <div v-if="telegramChats.length" class="chat-list">
                <button
                  v-for="chat in telegramChats"
                  :key="chat.id"
                  type="button"
                  class="chat-chip"
                  :class="{ active: chatSelected(chat.id) }"
                  :aria-pressed="chatSelected(chat.id)"
                  @click="pickChat(chat)"
                >
                  <span class="chat-chip-id">{{ chat.id }}</span>
                  <span class="chat-chip-meta">{{ chat.type_label }} · {{ chat.title }}</span>
                  <span v-if="chatSelected(chat.id)" class="chat-chip-badge">已选</span>
                </button>
              </div>
            </el-form-item>
            <el-form-item label="Bot Token">
              <el-input
                v-model="secrets.telegram_bot_token"
                type="password"
                show-password
                :placeholder="secretsStatus.telegram_bot_token_set ? '已保存，留空则不修改' : '从 BotFather 获取'"
              />
            </el-form-item>
            <el-form-item label="发送走代理">
              <el-switch v-model="secrets.telegram_use_proxy" />
              <span class="muted" style="margin-left: 10px; font-size: 13px">
                {{ telegramProxyHint }}
              </span>
            </el-form-item>
            <el-form-item>
              <el-button :loading="testing === 'telegram'" @click="testNotify('telegram')">
                测试 Telegram
              </el-button>
              <span class="muted" style="margin-left: 10px; font-size: 13px">请先保存再测试</span>
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <el-tab-pane label="邮件" name="email">
          <el-form label-width="160px" style="max-width: 640px">
            <el-form-item label="启用邮件">
              <el-switch v-model="form.notify_email_enabled" />
            </el-form-item>
            <el-form-item label="收件邮箱">
              <el-input v-model="form.notify_email_to" placeholder="your-email@domain.com" />
            </el-form-item>
            <el-form-item label="SMTP 服务器">
              <el-input v-model="secrets.smtp_host" placeholder="如 smtp.gmail.com" />
            </el-form-item>
            <el-form-item label="SMTP 端口">
              <el-input v-model="secrets.smtp_port" placeholder="587" style="width: 160px" />
            </el-form-item>
            <el-form-item label="SMTP 用户名">
              <el-input v-model="secrets.smtp_user" placeholder="登录邮箱或账号" />
            </el-form-item>
            <el-form-item label="SMTP 密码">
              <el-input
                v-model="secrets.smtp_password"
                type="password"
                show-password
                :placeholder="secretsStatus.smtp_password_set ? '已保存，留空则不修改' : '授权码或密码'"
              />
            </el-form-item>
            <el-form-item label="发件人地址">
              <el-input v-model="secrets.smtp_from" placeholder="可空，默认用 SMTP 用户名" />
            </el-form-item>
            <el-form-item label="发送走代理">
              <el-switch v-model="secrets.email_use_proxy" />
              <span class="muted" style="margin-left: 10px; font-size: 13px">
                {{ emailProxyHint }}
              </span>
            </el-form-item>
            <el-form-item>
              <el-button :loading="testing === 'email'" @click="testNotify('email')">
                测试邮件
              </el-button>
              <span class="muted" style="margin-left: 10px; font-size: 13px">请先保存再测试</span>
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <el-tab-pane label="Bark" name="bark">
          <el-form label-width="160px" style="max-width: 720px">
            <el-form-item label="启用 Bark">
              <el-switch v-model="form.notify_bark_enabled" />
            </el-form-item>
            <el-form-item label="服务器地址">
              <el-input v-model="secrets.bark_url" placeholder="https://api.day.app" />
              <p class="field-hint">必须是 HTTPS。填 App 首页整段 URL 时，末尾设备 Key 会去掉，只留服务器根地址。</p>
            </el-form-item>
            <el-form-item label="设备 Key">
              <div class="key-list">
                <div v-for="(row, index) in barkKeys" :key="index" class="chat-id-row">
                  <el-input
                    v-if="row.keep == null"
                    v-model="row.key"
                    type="password"
                    show-password
                    placeholder="从 Bark 首页复制，或粘贴整段推送 URL"
                  />
                  <el-input v-else :model-value="row.mask" disabled />
                  <el-button @click="removeBarkKey(index)">删除</el-button>
                </div>
                <el-button size="small" @click="barkKeys.push({ key: '' })">添加设备</el-button>
              </div>
              <p class="field-hint">一台设备一个 Key。通知会推送到列表里的全部设备。已保存的 Key 只显示掩码，删除后保存才会去掉。</p>
            </el-form-item>
            <el-form-item label="标题前缀">
              <el-input v-model="secrets.bark_title" placeholder="可空。填写后加在每条通知标题前" />
            </el-form-item>
            <el-form-item label="分组">
              <el-input v-model="secrets.bark_group" placeholder="billing" style="width: 240px" />
              <p class="field-hint">测试发送固定使用 integration-test，方便在 App 里单独静音。</p>
            </el-form-item>
            <el-form-item label="图标">
              <el-input v-model="secrets.bark_icon" placeholder="可空，必须是 HTTPS 图片地址" />
            </el-form-item>
            <el-form-item label="铃声">
              <el-select
                v-model="secrets.bark_sound"
                filterable
                allow-create
                clearable
                placeholder="默认系统铃声"
                style="width: 280px"
              >
                <el-option v-for="name in barkSounds" :key="name" :label="name" :value="name" />
              </el-select>
              <p class="field-hint">只填文件名，不要带 .caf。未知名称会回退系统默认音。</p>
            </el-form-item>
            <el-form-item label="提醒级别">
              <el-select v-model="secrets.bark_level" style="width: 280px">
                <el-option label="active · 立即提醒" value="active" />
                <el-option label="timeSensitive · 专注模式也提醒" value="timeSensitive" />
                <el-option label="passive · 不亮屏" value="passive" />
              </el-select>
            </el-form-item>
            <el-form-item label="推送加密">
              <el-switch v-model="secrets.bark_encrypt" />
              <span class="muted" style="margin-left: 10px; font-size: 13px">
                开启后只提交密文。加密失败不会改发明文。
              </span>
            </el-form-item>
            <el-form-item label="加密算法">
              <el-select v-model="secrets.bark_cipher" style="width: 320px">
                <el-option label="AES-256-GCM（推荐，密钥 32 位）" value="aes256-gcm" />
                <el-option label="AES-128-GCM（密钥 16 位）" value="aes128-gcm" />
                <el-option label="AES-256-CBC（密钥 32 位）" value="aes256-cbc" />
                <el-option label="AES-128-CBC（密钥 16 位）" value="aes128-cbc" />
              </el-select>
            </el-form-item>
            <el-form-item label="加密密钥">
              <el-input
                v-model="secrets.bark_encryption_key"
                type="password"
                show-password
                :placeholder="secretsStatus.bark_encryption_key_set ? '已保存，留空则不修改' : 'ASCII，长度与算法一致'"
              />
              <p class="field-hint">与 App「推送加密」里的 KEY 相同。只用 ASCII，不要中文。GCM 的 IV 每次随机 12 位并随请求发送。</p>
            </el-form-item>
            <el-form-item label="Basic Auth 用户">
              <el-input v-model="secrets.bark_auth_user" placeholder="自建反代可空" />
            </el-form-item>
            <el-form-item label="Basic Auth 密码">
              <el-input
                v-model="secrets.bark_auth_password"
                type="password"
                show-password
                :placeholder="secretsStatus.bark_auth_password_set ? '已保存，留空则不修改' : '自建反代可空'"
              />
            </el-form-item>
            <el-form-item label="发送走代理">
              <el-switch v-model="secrets.bark_use_proxy" />
              <span class="muted" style="margin-left: 10px; font-size: 13px">
                {{ barkProxyHint }}
              </span>
            </el-form-item>
            <el-form-item>
              <el-button :loading="testing === 'bark'" @click="testNotify('bark')">测试 Bark</el-button>
              <span class="muted" style="margin-left: 10px; font-size: 13px">
                按当前开关、服务器地址和设备 Key 测试，不必先保存。成功只表示已交给 APNs。
              </span>
            </el-form-item>
          </el-form>
        </el-tab-pane>

        <el-tab-pane label="信用卡" name="card">
          <el-form label-width="180px" style="max-width: 720px">
            <el-form-item label="复用资产 Telegram">
              <el-switch v-model="form.card_telegram_reuse" />
              <span class="muted" style="margin-left: 10px; font-size: 13px">
                打开后，信用卡通知走资产 Telegram 的机器人和 Chat ID
              </span>
            </el-form-item>
            <template v-if="!form.card_telegram_reuse">
              <el-form-item label="信用卡 Chat ID">
                <div class="chat-id-row">
                  <el-input v-model="form.card_telegram_chat_id" placeholder="可填多个，用逗号或顿号分隔" />
                  <el-button :loading="fetchingCardChats" @click="fetchCardChatIds">
                    {{ fetchingCardChats ? "等待群内 /start…" : "获取 Chat ID" }}
                  </el-button>
                </div>
              </el-form-item>
              <div v-if="cardTelegramChats.length" class="chat-list">
                <button
                  v-for="chat in cardTelegramChats"
                  :key="chat.id"
                  type="button"
                  class="chat-chip"
                  :class="{ on: cardChatSelected(chat.id) }"
                  @click="pickCardChat(chat)"
                >
                  <strong>{{ chat.title }}</strong>
                  <span>{{ chat.type_label }} · {{ chat.id }}</span>
                </button>
              </div>
              <el-form-item label="信用卡 Bot Token">
                <el-input
                  v-model="secrets.card_telegram_bot_token"
                  type="password"
                  show-password
                  :placeholder="secretsStatus.card_telegram_bot_token_set ? '已保存，留空则不修改' : '信用卡专用，从 BotFather 获取'"
                />
              </el-form-item>
              <el-form-item label="发送走代理">
                <el-switch v-model="secrets.card_telegram_use_proxy" />
              </el-form-item>
              <el-form-item>
                <el-button :loading="testing === 'card-telegram'" @click="testNotify('card-telegram')">
                  测试信用卡 Telegram
                </el-button>
              </el-form-item>
            </template>

            <el-form-item label="复用资产邮件">
              <el-switch v-model="form.card_email_reuse" />
              <span class="muted" style="margin-left: 10px; font-size: 13px">
                打开后发给资产邮件收件人。关闭后，信用卡通知不发邮件
              </span>
            </el-form-item>

            <el-form-item label="复用资产 Bark">
              <el-switch v-model="form.card_bark_reuse" />
              <span class="muted" style="margin-left: 10px; font-size: 13px">
                打开后，信用卡通知走资产 Bark 的服务器和设备
              </span>
            </el-form-item>
            <template v-if="!form.card_bark_reuse">
              <el-form-item label="信用卡 Bark 服务器">
                <el-input v-model="secrets.card_bark_url" placeholder="https://api.day.app" />
              </el-form-item>
              <el-form-item label="信用卡设备 Key">
                <div v-for="(row, index) in cardBarkKeys" :key="index" class="chat-id-row">
                  <el-input
                    v-model="row.key"
                    type="password"
                    show-password
                    :placeholder="row.mask || '设备 Key'"
                  />
                  <el-button text type="danger" @click="removeCardBarkKey(index)">删除</el-button>
                </div>
                <el-button size="small" @click="cardBarkKeys.push({ key: '' })">添加设备</el-button>
              </el-form-item>
              <el-form-item label="标题前缀">
                <el-input v-model="secrets.card_bark_title" placeholder="可空" />
              </el-form-item>
              <el-form-item label="分组">
                <el-input v-model="secrets.card_bark_group" placeholder="billing" style="width: 240px" />
              </el-form-item>
              <el-form-item label="加密">
                <el-switch v-model="secrets.card_bark_encrypt" />
              </el-form-item>
              <el-form-item v-if="secrets.card_bark_encrypt" label="加密密钥">
                <el-input
                  v-model="secrets.card_bark_encryption_key"
                  type="password"
                  show-password
                  :placeholder="secretsStatus.card_bark_encryption_key_set ? '已保存，留空则不修改' : 'ASCII，长度与算法一致'"
                />
              </el-form-item>
              <el-form-item label="发送走代理">
                <el-switch v-model="secrets.card_bark_use_proxy" />
              </el-form-item>
              <el-form-item>
                <el-button :loading="testing === 'card-bark'" @click="testNotify('card-bark')">
                  测试信用卡 Bark
                </el-button>
              </el-form-item>
            </template>
          </el-form>
        </el-tab-pane>

        <el-tab-pane label="网络代理" name="proxy">
          <el-form label-width="160px" style="max-width: 640px">
            <el-form-item label="启用代理">
              <el-switch v-model="secrets.proxy_enabled" />
            </el-form-item>
            <el-form-item label="代理类型">
              <el-select v-model="secrets.proxy_type" style="width: 200px">
                <el-option label="HTTP" value="http" />
                <el-option label="HTTPS" value="https" />
                <el-option label="SOCKS5" value="socks5" />
              </el-select>
            </el-form-item>
            <el-form-item label="代理主机">
              <el-input v-model="secrets.proxy_host" placeholder="如 127.0.0.1" />
            </el-form-item>
            <el-form-item label="代理端口">
              <el-input v-model="secrets.proxy_port" placeholder="7890" style="width: 160px" />
            </el-form-item>
            <el-form-item label="代理用户名">
              <el-input v-model="secrets.proxy_user" placeholder="可空" />
            </el-form-item>
            <el-form-item label="代理密码">
              <el-input
                v-model="secrets.proxy_password"
                type="password"
                show-password
                :placeholder="secretsStatus.proxy_password_set ? '已保存，留空则不修改' : '可空'"
              />
            </el-form-item>
            <p class="notify-hint proxy-note">
              Telegram 与 Bark 默认走代理（HTTP 或 SOCKS5）。
              邮件 SMTP 只能走 SOCKS5；HTTP/HTTPS 代理对邮件无效。
              各通道仍可在自己的 Tab 里单独关闭「发送走代理」。
            </p>
          </el-form>
        </el-tab-pane>
      </el-tabs>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage } from "element-plus";
import { api } from "../api";

const form = ref({
  card_telegram_reuse: true,
  card_email_reuse: true,
  card_bark_reuse: true,
  card_telegram_chat_id: "",
  notify_card_enabled: true,
});
const rateRows = ref([]);
const testing = ref("");
// 开机自启动的真相在注册表里，不跟 form 一起保存：开关即时写入。
const autostart = ref({ supported: false, reason: "", enabled: false, stale: false, target: "" });
const autostartBusy = ref(false);
const fetchingChats = ref(false);
const fetchingCardChats = ref(false);
const telegramChats = ref([]);
const cardTelegramChats = ref([]);
const notifyTab = ref("telegram");
const barkKeys = ref([{ key: "" }]);
const cardBarkKeys = ref([{ key: "" }]);
const barkSounds = [
  "alarm",
  "anticipate",
  "bell",
  "birdsong",
  "bloom",
  "calypso",
  "chime",
  "choo",
  "descent",
  "electronic",
  "fanfare",
  "glass",
  "gotosleep",
  "healthnotification",
  "horn",
  "ladder",
  "mailsent",
  "minuet",
  "multiwayinvitation",
  "newmail",
  "newsflash",
  "noir",
  "paymentsuccess",
  "shake",
  "sherwoodforest",
  "silence",
  "spell",
  "suspense",
  "telegraph",
  "tiptoes",
  "typewriters",
  "update",
];
const secretsStatus = ref({
  telegram_bot_token_set: false,
  smtp_password_set: false,
  proxy_password_set: false,
  bark_device_key_set: false,
  bark_encryption_key_set: false,
  bark_auth_password_set: false,
});
const secrets = reactive({
  telegram_bot_token: "",
  smtp_host: "",
  smtp_port: "587",
  smtp_user: "",
  smtp_password: "",
  smtp_from: "",
  proxy_enabled: false,
  proxy_type: "http",
  proxy_host: "",
  proxy_port: "7890",
  proxy_user: "",
  proxy_password: "",
  telegram_use_proxy: true,
  email_use_proxy: false,
  bark_url: "https://api.day.app",
  bark_device_key: "",
  bark_title: "",
  bark_group: "billing",
  bark_icon: "",
  bark_sound: "",
  bark_level: "active",
  bark_encrypt: false,
  bark_cipher: "aes256-gcm",
  bark_encryption_key: "",
  bark_auth_user: "",
  bark_auth_password: "",
  bark_use_proxy: true,
  card_telegram_bot_token: "",
  card_telegram_use_proxy: true,
  card_bark_url: "https://api.day.app",
  card_bark_title: "",
  card_bark_group: "billing",
  card_bark_encrypt: false,
  card_bark_encryption_key: "",
  card_bark_use_proxy: true,
});

const telegramProxyHint = computed(() => {
  if (!secrets.telegram_use_proxy) return "直连发送";
  if (!secrets.proxy_enabled || !secrets.proxy_host) return "已勾选，但代理页尚未配好，仍会直连";
  return `经 ${secrets.proxy_type.toUpperCase()} ${secrets.proxy_host}:${secrets.proxy_port || "7890"}`;
});

const barkProxyHint = computed(() => {
  if (!secrets.bark_use_proxy) return "直连发送";
  if (!secrets.proxy_enabled || !secrets.proxy_host) return "已勾选，但代理页尚未配好，仍会直连";
  return `经 ${secrets.proxy_type.toUpperCase()} ${secrets.proxy_host}:${secrets.proxy_port || "7890"}`;
});

const emailProxyHint = computed(() => {
  if (!secrets.email_use_proxy) return "直连 SMTP";
  if (!secrets.proxy_enabled || !secrets.proxy_host) return "已勾选，但代理页尚未配好，仍会直连";
  if (secrets.proxy_type !== "socks5") return "邮件只能走 SOCKS5，请到代理页改类型";
  return `经 SOCKS5 ${secrets.proxy_host}:${secrets.proxy_port || "7890"}`;
});

function cardBarkKeyPayload() {
  return cardBarkKeys.value
    .map((row) => (row.keep !== undefined && !row.key ? { keep: row.keep } : { key: row.key || "" }))
    .filter((row) => row.keep !== undefined || row.key);
}

function removeCardBarkKey(index) {
  cardBarkKeys.value.splice(index, 1);
  if (!cardBarkKeys.value.length) cardBarkKeys.value.push({ key: "" });
}

function barkKeyPayload() {
  return barkKeys.value
    .map((row) => (row.keep != null ? { keep: row.keep } : { key: (row.key || "").trim() }))
    .filter((row) => row.keep != null || row.key);
}

function removeBarkKey(index) {
  barkKeys.value.splice(index, 1);
  if (!barkKeys.value.length) barkKeys.value.push({ key: "" });
}

function notifyDetail(payload, fallback) {
  const d = payload?.detail;
  if (typeof d === "string" && d) return d;
  if (d && typeof d === "object" && typeof d.detail === "string") return d.detail;
  return fallback;
}

async function applyAutostart(next) {
  autostartBusy.value = true;
  try {
    autostart.value = await api.setAutostart(!!next);
    ElMessage.success(autostart.value.enabled ? "已设置开机自启动" : "已取消开机自启动");
  } catch (e) {
    // 写注册表失败时把开关拨回真实状态，不能让界面和系统不一致。
    try {
      autostart.value = await api.autostart();
    } catch {
      autostart.value = { ...autostart.value, enabled: !next };
    }
    ElMessage.error(e?.message || "设置开机自启动失败");
  } finally {
    autostartBusy.value = false;
  }
}

async function load() {
  form.value = await api.settings();
  rateRows.value = Object.entries(form.value.rates || {}).map(([code, rate]) => ({ code, rate }));
  try {
    autostart.value = await api.autostart();
  } catch {
    autostart.value = { supported: false, reason: "读取开机自启动状态失败。", enabled: false, stale: false, target: "" };
  }
  const status = await api.notifySecrets();
  secretsStatus.value = status;
  secrets.telegram_bot_token = "";
  secrets.smtp_password = "";
  secrets.proxy_password = "";
  secrets.bark_device_key = "";
  secrets.bark_encryption_key = "";
  secrets.bark_auth_password = "";
  secrets.bark_url = status.bark_url || "https://api.day.app";
  secrets.bark_title = status.bark_title || "";
  secrets.bark_group = status.bark_group || "billing";
  secrets.bark_icon = status.bark_icon || "";
  secrets.bark_sound = status.bark_sound || "";
  secrets.bark_level = status.bark_level || "active";
  secrets.bark_encrypt = !!status.bark_encrypt;
  secrets.bark_cipher = status.bark_cipher || "aes256-gcm";
  secrets.bark_auth_user = status.bark_auth_user || "";
  secrets.bark_use_proxy = status.bark_use_proxy !== false;
  const savedKeys = status.bark_device_keys || [];
  barkKeys.value = savedKeys.length
    ? savedKeys.map((item) => ({ keep: item.index, mask: item.mask, key: "" }))
    : [{ key: "" }];
  secrets.smtp_host = status.smtp_host || "";
  secrets.smtp_port = status.smtp_port || "587";
  secrets.smtp_user = status.smtp_user || "";
  secrets.smtp_from = status.smtp_from || "";
  secrets.proxy_enabled = !!status.proxy_enabled;
  secrets.proxy_type = status.proxy_type || "http";
  secrets.proxy_host = status.proxy_host || "";
  secrets.proxy_port = status.proxy_port || "7890";
  secrets.proxy_user = status.proxy_user || "";
  secrets.telegram_use_proxy = status.telegram_use_proxy !== false;
  secrets.email_use_proxy = !!status.email_use_proxy;
  secrets.card_telegram_bot_token = "";
  secrets.card_bark_encryption_key = "";
  secrets.card_telegram_use_proxy = status.card_telegram_use_proxy !== false;
  secrets.card_bark_url = status.card_bark_url || "https://api.day.app";
  secrets.card_bark_title = status.card_bark_title || "";
  secrets.card_bark_group = status.card_bark_group || "billing";
  secrets.card_bark_encrypt = !!status.card_bark_encrypt;
  secrets.card_bark_use_proxy = status.card_bark_use_proxy !== false;
  const savedCardKeys = status.card_bark_device_keys || [];
  cardBarkKeys.value = savedCardKeys.length
    ? savedCardKeys.map((item) => ({ keep: item.index, mask: item.mask, key: "" }))
    : [{ key: "" }];
}

async function save() {
  const rates = {};
  for (const r of rateRows.value) {
    if (r.code) rates[r.code.toUpperCase()] = Number(r.rate);
  }
  await api.saveSettings({ ...form.value, rates, base_currency: form.value.base_currency.toUpperCase() });
  const body = {
    smtp_host: secrets.smtp_host,
    smtp_port: secrets.smtp_port,
    smtp_user: secrets.smtp_user,
    smtp_from: secrets.smtp_from,
    proxy_enabled: secrets.proxy_enabled ? "1" : "0",
    proxy_type: secrets.proxy_type,
    proxy_host: secrets.proxy_host,
    proxy_port: secrets.proxy_port,
    proxy_user: secrets.proxy_user,
    telegram_use_proxy: secrets.telegram_use_proxy ? "1" : "0",
    email_use_proxy: secrets.email_use_proxy ? "1" : "0",
    bark_url: secrets.bark_url,
    bark_title: secrets.bark_title,
    bark_group: secrets.bark_group,
    bark_icon: secrets.bark_icon,
    bark_sound: secrets.bark_sound || "",
    bark_level: secrets.bark_level,
    bark_encrypt: secrets.bark_encrypt ? "1" : "0",
    bark_cipher: secrets.bark_cipher,
    bark_auth_user: secrets.bark_auth_user,
    bark_use_proxy: secrets.bark_use_proxy ? "1" : "0",
    bark_device_keys: barkKeyPayload(),
    card_telegram_use_proxy: secrets.card_telegram_use_proxy ? "1" : "0",
    card_bark_url: secrets.card_bark_url,
    card_bark_title: secrets.card_bark_title,
    card_bark_group: secrets.card_bark_group,
    card_bark_encrypt: secrets.card_bark_encrypt ? "1" : "0",
    card_bark_use_proxy: secrets.card_bark_use_proxy ? "1" : "0",
    card_bark_device_keys: cardBarkKeyPayload(),
  };
  if (secrets.telegram_bot_token) body.telegram_bot_token = secrets.telegram_bot_token;
  if (secrets.card_telegram_bot_token) body.card_telegram_bot_token = secrets.card_telegram_bot_token;
  if (secrets.smtp_password) body.smtp_password = secrets.smtp_password;
  if (secrets.proxy_password) body.proxy_password = secrets.proxy_password;
  if (secrets.bark_encryption_key) body.bark_encryption_key = secrets.bark_encryption_key;
  if (secrets.card_bark_encryption_key) body.card_bark_encryption_key = secrets.card_bark_encryption_key;
  if (secrets.bark_auth_password) body.bark_auth_password = secrets.bark_auth_password;
  await api.saveNotifySecrets(body);
  ElMessage.success("已保存设置与本机加密配置");
  load();
}

function chatIdList(raw) {
  const seen = new Set();
  const ids = [];
  for (const part of String(raw || "").split(/[,，、;\s]+/)) {
    const item = part.trim();
    if (!item || seen.has(item)) continue;
    seen.add(item);
    ids.push(item);
  }
  return ids;
}

function chatSelected(id) {
  return chatIdList(form.value.notify_telegram_chat_id).includes(String(id));
}

function setChatIds(ids) {
  form.value.notify_telegram_chat_id = ids.join(", ");
}

function cardChatSelected(id) {
  return chatIdList(form.value.card_telegram_chat_id).includes(String(id));
}

function setCardChatIds(ids) {
  form.value.card_telegram_chat_id = ids.join(", ");
}

function pickCardChat(chat) {
  const id = String(chat.id);
  const ids = chatIdList(form.value.card_telegram_chat_id);
  const index = ids.indexOf(id);
  if (index >= 0) {
    ids.splice(index, 1);
    setCardChatIds(ids);
    return;
  }
  ids.push(id);
  setCardChatIds(ids);
}

function pickChat(chat) {
  const id = String(chat.id);
  const ids = chatIdList(form.value.notify_telegram_chat_id);
  const index = ids.indexOf(id);
  if (index >= 0) {
    ids.splice(index, 1);
    setChatIds(ids);
    ElMessage.success(`已取消 ${chat.type_label} ${chat.title}`);
    return;
  }
  ids.push(id);
  setChatIds(ids);
  ElMessage.success(`已选中 ${chat.type_label} ${chat.title}`);
}

async function fetchChatIds() {
  fetchingChats.value = true;
  try {
    if (secrets.telegram_bot_token) {
      await api.saveNotifySecrets({ telegram_bot_token: secrets.telegram_bot_token });
      secrets.telegram_bot_token = "";
      secretsStatus.value.telegram_bot_token_set = true;
    }
    if (!secretsStatus.value.telegram_bot_token_set) {
      ElMessage.warning("请先填写并保存 Bot Token");
      return;
    }
    const ids = chatIdList(form.value.notify_telegram_chat_id);
    const typed = ids.length === 1 ? ids[0] : "";
    const data = await api.telegramChats({
      query: typed.startsWith("@") || /^-?\d+$/.test(typed) ? typed : "",
      wait: true,
    });
    const chats = data?.chats || [];
    telegramChats.value = chats;
    if (!chats.length) {
      ElMessage.warning(data?.hint || "还没有对话。请在群里发送 /start 后再获取");
      return;
    }
    if (chats.length === 1) {
      if (!chatSelected(chats[0].id)) pickChat(chats[0]);
      else ElMessage.success("该对话已在已选列表中");
      return;
    }
    ElMessage.success(`找到 ${chats.length} 个对话，点卡片可多选`);
  } catch (e) {
    ElMessage.error(notifyDetail(e.data, e.message || "获取 Chat ID 失败"));
  } finally {
    fetchingChats.value = false;
  }
}

async function fetchCardChatIds() {
  fetchingCardChats.value = true;
  try {
    if (secrets.card_telegram_bot_token) {
      await api.saveNotifySecrets({ card_telegram_bot_token: secrets.card_telegram_bot_token });
      secrets.card_telegram_bot_token = "";
      secretsStatus.value.card_telegram_bot_token_set = true;
    }
    if (!secretsStatus.value.card_telegram_bot_token_set) {
      ElMessage.warning("请先填写并保存信用卡 Bot Token");
      return;
    }
    const ids = chatIdList(form.value.card_telegram_chat_id);
    const typed = ids.length === 1 ? ids[0] : "";
    const data = await api.telegramChats({
      query: typed.startsWith("@") || /^-?\d+$/.test(typed) ? typed : "",
      wait: true,
      scope: "card",
    });
    const chats = data?.chats || [];
    cardTelegramChats.value = chats;
    if (!chats.length) {
      ElMessage.warning(data?.hint || "还没有对话。请在群里发送 /start 后再获取");
      return;
    }
    if (chats.length === 1 && !cardChatSelected(chats[0].id)) pickCardChat(chats[0]);
    else ElMessage.success(`找到 ${chats.length} 个对话，点卡片可多选`);
  } catch (e) {
    ElMessage.error(notifyDetail(e.data, e.message || "获取 Chat ID 失败"));
  } finally {
    fetchingCardChats.value = false;
  }
}

async function testNotify(channel) {
  testing.value = channel;
  try {
    const extra =
      channel === "bark"
        ? {
            bark_enabled: !!form.value.notify_bark_enabled,
            bark_url: secrets.bark_url || "",
            bark_device_keys: barkKeyPayload(),
          }
        : channel === "card-bark"
          ? {
              bark_url: secrets.card_bark_url || "",
              bark_device_keys: cardBarkKeyPayload(),
            }
          : {};
    const data = await api.testNotify(channel, extra);
    ElMessage.success(notifyDetail(data, "测试发送成功"));
  } catch (e) {
    ElMessage.error(notifyDetail(e.data, e.message || "测试发送失败"));
  } finally {
    testing.value = "";
  }
}

onMounted(load);
</script>

<style scoped>
.notify-hint {
  margin: -6px 0 16px;
  padding: 12px 14px;
  border-radius: 12px;
  background: #ecebff;
  color: #5b6478;
  font-size: 13px;
  line-height: 1.65;
}

.notify-hint code {
  padding: 1px 6px;
  border-radius: 6px;
  background: #fff;
  color: #6d5efc;
  font-size: 12px;
}

.notify-tabs {
  margin-top: 4px;
}

.notify-tabs :deep(.el-tabs__header) {
  margin-bottom: 18px;
}

.proxy-note {
  margin: 4px 0 0;
}

.chat-id-row {
  display: flex;
  gap: 8px;
  width: 100%;
}

.chat-id-row .el-input {
  flex: 1;
}

.key-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.field-hint {
  margin: 8px 0 0;
  color: #8b93a7;
  font-size: 12px;
  line-height: 1.5;
}

.chat-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 10px;
}

.chat-chip {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid #e4e7ef;
  border-radius: 10px;
  background: #f7f8fc;
  color: #1d2433;
  cursor: pointer;
  text-align: left;
}

.chat-chip:hover:not(.active) {
  border-color: #c9c4fb;
  background: #f4f3ff;
}

.chat-chip.active {
  padding-right: 64px;
  border-color: #6d5efc;
  background: #ecebff;
  box-shadow: inset 4px 0 0 #6d5efc;
}

.chat-chip-badge {
  position: absolute;
  top: 10px;
  right: 12px;
  padding: 2px 8px;
  border-radius: 999px;
  background: #6d5efc;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
}

.chat-chip-id {
  font-weight: 600;
}

.chat-chip-meta {
  color: #8b93a7;
  font-size: 12px;
}
</style>
