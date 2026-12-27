import assert from "node:assert/strict";
import test from "node:test";
import { isTelegramOwnerPrivateMessage } from "./telegram_auth.ts";

test("accepts only the configured owner in a private chat", () => {
  assert.equal(isTelegramOwnerPrivateMessage({from:{id:12345},chat:{id:12345,type:"private"}}, "12345"), true);
});
test("rejects a different sender or chat", () => {
  assert.equal(isTelegramOwnerPrivateMessage({from:{id:12346},chat:{id:12346,type:"private"}}, "12345"), false);
  assert.equal(isTelegramOwnerPrivateMessage({from:{id:12345},chat:{id:99999,type:"private"}}, "12345"), false);
});
test("rejects groups even when the owner is a member", () => {
  assert.equal(isTelegramOwnerPrivateMessage({from:{id:12345},chat:{id:-10012345,type:"supergroup"}}, "12345"), false);
});
test("fails closed when the owner ID or Telegram message identity is missing", () => {
  assert.equal(isTelegramOwnerPrivateMessage({from:{id:12345},chat:{id:12345,type:"private"}}, ""), false);
  assert.equal(isTelegramOwnerPrivateMessage({chat:{id:12345,type:"private"}}, "12345"), false);
});
