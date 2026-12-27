import { useEffect, useState } from "react";
import { fetchProtectedImage } from "../api/client.js";

/**
 * The profile photo needs the Bearer token (every API call except login does, spec §7), so an <img>
 * cannot load avatar_url directly. This loads it through the API client and returns a local object
 * URL, or null (no photo, still loading, or failed: the caller shows the default avatar icon).
 */
export function useAvatarSrc(avatarUrl) {
  const [src, setSrc] = useState(null);

  useEffect(() => {
    if (!avatarUrl) {
      setSrc(null);
      return undefined;
    }
    let objectUrl = null;
    let alive = true;
    fetchProtectedImage(avatarUrl).then((blob) => {
      if (!alive) return;
      objectUrl = blob ? URL.createObjectURL(blob) : null;
      setSrc(objectUrl);
    });
    return () => {
      alive = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [avatarUrl]);

  return src;
}
