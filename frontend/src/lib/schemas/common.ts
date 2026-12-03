import { z } from "zod";

export const ApiErrorPayloadSchema = z
  .object({
    error_code: z.string().optional(),
    detail: z.unknown().optional(),
    message: z.string().optional(),
  })
  .passthrough();

export interface ParsedApiError {
  errorCode?: string;
  message?: string;
}

export function parseApiErrorPayload(raw: unknown): ParsedApiError {
  const parsed = ApiErrorPayloadSchema.safeParse(raw);
  if (!parsed.success) {
    return {};
  }
  const { error_code, detail, message } = parsed.data;
  const textMessage =
    typeof detail === "string"
      ? detail
      : Array.isArray(detail) && detail.length > 0 && typeof detail[0]?.msg === "string"
        ? detail[0].msg
        : typeof message === "string"
          ? message
          : undefined;
  return {
    errorCode: error_code,
    message: textMessage,
  };
}
