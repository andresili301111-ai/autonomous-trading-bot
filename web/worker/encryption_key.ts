export function decodeEncryptionKeyBytes(encoded: string): Uint8Array {
  // Clipboard commands such as `openssl rand -hex 32 | pbcopy` may include
  // a trailing newline. Ignore surrounding whitespace, not internal characters.
  const value = encoded.trim();
  if (/^[0-9a-fA-F]{64}$/.test(value)) {
    return Uint8Array.from(value.match(/.{2}/g)!, pair => Number.parseInt(pair, 16));
  }
  const normalized = value.replace(/-/g, "+").replace(/_/g, "/");
  if (!/^[A-Za-z0-9+/]*={0,2}$/.test(normalized)) {
    throw new Error("demo_credentials_encryption_key_invalid");
  }
  try {
    const binary = atob(normalized + "=".repeat((4 - normalized.length % 4) % 4));
    return Uint8Array.from(binary, character => character.charCodeAt(0));
  } catch {
    throw new Error("demo_credentials_encryption_key_invalid");
  }
}
