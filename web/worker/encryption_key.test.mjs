import assert from "node:assert/strict";
import test from "node:test";
import { decodeEncryptionKeyBytes } from "./encryption_key.ts";

const expected = Uint8Array.from({ length: 32 }, (_, index) => index);

test("decodes a 64-character hexadecimal AES key", () => {
  const hex = Array.from(expected, byte => byte.toString(16).padStart(2, "0")).join("");
  assert.deepEqual(decodeEncryptionKeyBytes(hex), expected);
});

test("decodes an unpadded base64url AES key", () => {
  const binary = String.fromCharCode(...expected);
  const base64url = btoa(binary).replace(/=/g, "").replace(/\+/g, "-").replace(/\//g, "_");
  assert.deepEqual(decodeEncryptionKeyBytes(base64url), expected);
});

test("decodes a padded standard base64 AES key", () => {
  const binary = String.fromCharCode(...expected);
  assert.deepEqual(decodeEncryptionKeyBytes(btoa(binary)), expected);
});

test("rejects malformed encryption key encodings", () => {
  assert.throws(() => decodeEncryptionKeyBytes("not-a-key"), /demo_credentials_encryption_key_invalid/);
});
