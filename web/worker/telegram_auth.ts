/** Owner-only Telegram private-chat authorization. */
export function isTelegramOwnerPrivateMessage(message: unknown, allowedUserId: string): boolean {
  if (!allowedUserId || !message || typeof message !== "object") return false;
  const value = message as {from?:unknown;chat?:unknown};
  if (!value.from || typeof value.from !== "object" || !value.chat || typeof value.chat !== "object") return false;
  const sender = value.from as {id?:unknown};
  const chat = value.chat as {id?:unknown;type?:unknown};
  if (chat.type !== "private" || sender.id === undefined || chat.id === undefined) return false;
  return String(sender.id) === allowedUserId && String(chat.id) === allowedUserId;
}
