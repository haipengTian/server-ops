export default {
  async email(message, env) {
    const webhookUrl = env.MAIL_CENTER_WEBHOOK_URL;
    const secret = env.INBOUND_WEBHOOK_SECRET;
    if (!webhookUrl || !secret) {
      throw new Error("Missing MAIL_CENTER_WEBHOOK_URL or INBOUND_WEBHOOK_SECRET");
    }

    const rawBytes = new Uint8Array(await new Response(message.raw).arrayBuffer());
    const bodyHashBuf = await crypto.subtle.digest("SHA-256", rawBytes);
    const bodyHash = [...new Uint8Array(bodyHashBuf)]
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");

    const timestamp = Math.floor(Date.now() / 1000).toString();
    const from = message.from || "";
    const to = message.to || "";
    const payload = `${timestamp}\n${from}\n${to}\n${bodyHash}`;

    const key = await crypto.subtle.importKey(
      "raw",
      new TextEncoder().encode(secret),
      { name: "HMAC", hash: "SHA-256" },
      false,
      ["sign"]
    );
    const sigBuf = await crypto.subtle.sign(
      "HMAC",
      key,
      new TextEncoder().encode(payload)
    );
    const sigHex = [...new Uint8Array(sigBuf)]
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");

    const resp = await fetch(webhookUrl, {
      method: "POST",
      headers: {
        "Content-Type": "message/rfc822",
        "X-Mail-Timestamp": timestamp,
        "X-Mail-Signature": `sha256=${sigHex}`,
        "X-Mail-From": from,
        "X-Mail-To": to,
      },
      body: rawBytes,
    });

    if (resp.status >= 400 && resp.status < 500) {
      const text = await resp.text();
      message.setReject(`Rejected by mail-center (${resp.status}): ${text}`);
      return;
    }
    if (!resp.ok) {
      throw new Error(`mail-center temporary error: HTTP ${resp.status}`);
    }
  },
};
