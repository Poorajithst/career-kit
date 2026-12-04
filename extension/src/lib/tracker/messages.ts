/**
 * Side panel → service worker tracker messages (zod-checked
 * payloads, fixed operations). No field chooses a tracker path, method or URL: the
 * SW reads the tab URL itself and the client builds every path.
 */
import { z } from 'zod';

/** Port the side panel opens for TRACKER_STATE / TRACKER_SUBMIT_HINT / TRACKER_MODE pushes. */
export const TRACKER_PORT = 'mira-tracker';

const packetId = z.number().int().positive().max(Number.MAX_SAFE_INTEGER);

export const trackerMessageSchema = z.discriminatedUnion('type', [
  z.strictObject({ type: z.literal('TRACKER_MODE') }),
  z.strictObject({ type: z.literal('TRACKER_LOOKUP') }),
  z.strictObject({ type: z.literal('TRACKER_PICK'), packetId }),
  z.strictObject({ type: z.literal('TRACKER_SUBMITTED'), packetId }),
  // Sent by the side panel at the end of its countdown, or by its Cancel button (D3).
  z.strictObject({ type: z.literal('TRACKER_AUTO_SUBMIT'), packetId }),
  z.strictObject({ type: z.literal('TRACKER_AUTO_CANCEL'), packetId }),
  z.strictObject({ type: z.literal('TRACKER_TEST') }),
  z.strictObject({ type: z.literal('TRACKER_TOKEN_SET'), token: z.string().max(600) }),
  z.strictObject({ type: z.literal('TRACKER_TOKEN_CLEAR') }),
]);

export type TrackerMessage = z.infer<typeof trackerMessageSchema>;

/** True for anything that claims to be a tracker message (validated afterwards). */
export function isTrackerMessageType(message: unknown): boolean {
  const type = (message as { type?: unknown } | null)?.type;
  return typeof type === 'string' && type.startsWith('TRACKER_');
}
