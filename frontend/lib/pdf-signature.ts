import { toast } from "sonner";

/** The PDF endpoints send `X-Signature: missing` when no signature is on file:
 *  the letter is still made, just unsigned. Say so, since it is easy to miss
 *  until the letter has already gone out. */
export function warnIfUnsigned(res: Response) {
  if (res.headers.get("X-Signature") === "missing") {
    toast.warning("This PDF has no signature — none is saved yet. Draw one under Settings → Signature.",
                  { duration: 10_000 });
  }
}
