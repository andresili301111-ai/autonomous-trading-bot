export function decodeEncryptionKeyBytes(encoded: string): Uint8Array {
  if (/^[0-9a-fA-F]{64}$/.test(encoded)) {
    return Uint8Array.from(encoded.match(/.{2}/g)!, pair => Number.parseInt(pair, 16));
  }
  const normalized = encoded.replace(/-/g, "+").replace(/_/g, "/");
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
