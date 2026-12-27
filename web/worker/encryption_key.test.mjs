import assert from "node:assert/strict";
import test from "node:test";
import { decodeEncryptionKeyBytes } from "./encryption_key.ts";

const expected = Uint8Array.from({ length: 32 }, (_, index) => index);
const hex = Array.from(expected, byte => byte.toString(16).padStart(2, "0")).join("");
const binary = String.fromCharCode(...expected);
const base64url = btoa(binary).replace(/=/g, "").replace(/\+/g, "-").replace(/\//g, "_");

test("decodes a 64-character hexadecimal AES key", () => {
  assert.deepEqual(decodeEncryptionKeyBytes(hex), expected);
});

test("decodes hexadecimal keys copied with surrounding whitespace", () => {
  const pasted = " " + String.fromCharCode(10) + hex + String.fromCharCode(13, 10) + " ";
  assert.deepEqual(decodeEncryptionKeyBytes(pasted), expected);
});

test("decodes an unpadded base64url AES key", () => {
  assert.deepEqual(decodeEncryptionKeyBytes(base64url), expected);
});

test("decodes a padded standard base64 AES key", () => {
  assert.deepEqual(decodeEncryptionKeyBytes(btoa(binary)), expected);
});

test("rejects malformed encryption key encodings", () => {
  assert.throws(() => decodeEncryptionKeyBytes("not-a-key"), /demo_credentials_encryption_key_encoding_invalid/);
});

test("distinguishes a hexadecimal key with the wrong byte length", () => {
  assert.throws(() => decodeEncryptionKeyBytes("a".repeat(62)), /demo_credentials_encryption_key_length_invalid/);
});

test("distinguishes a valid base64 encoding with the wrong byte length", () => {
  assert.throws(() => decodeEncryptionKeyBytes(btoa("short")), /demo_credentials_encryption_key_length_invalid/);
});
