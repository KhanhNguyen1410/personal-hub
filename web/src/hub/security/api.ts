import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch, holdPage } from "../auth/api";

const MFA = "/api/core/v1/auth/2fa";
const STATUS_KEY = ["mfa"];

export interface MfaStatus {
  enabled: boolean;
  required: boolean;
  confirmed_at: string | null;
  recovery_codes_left: number;
}

/** Password and current code, asked again before a sensitive change. */
export interface Proof {
  password: string;
  code: string;
}

export interface DeviceSetup {
  secret: string;
  qr: string;
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await apiFetch(`${MFA}/${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return (await response.json()) as T;
}

/** Codes the server replaces and shows once: do not leave the page before they arrive. */
async function postForCodes(path: string, body: unknown): Promise<string[]> {
  const release = holdPage();
  try {
    return (await post<{ recovery_codes: string[] }>(path, body)).recovery_codes;
  } finally {
    release();
  }
}

export function useMfaStatus() {
  return useQuery({
    queryKey: STATUS_KEY,
    queryFn: async () => (await (await apiFetch(MFA)).json()) as MfaStatus,
  });
}

// WATCH: gcTime 0: kết quả có secret hoặc mã khôi phục, không để nằm lại trong cache của React Query
// sau khi rời trang.
export function useStartDevice() {
  return useMutation({
    gcTime: 0,
    mutationFn: (proof: Proof) => post<DeviceSetup>("device", proof),
  });
}

// `onCodes` belongs to the hook, not to `mutate`: it must run even if the form is gone by then.
export function useConfirmDevice(onCodes: (codes: string[]) => void) {
  return useMutation({
    gcTime: 0,
    onSuccess: onCodes,
    mutationFn: (code: string) => postForCodes("device/confirm", { code }),
  });
}

export function useNewRecoveryCodes(onCodes: (codes: string[]) => void) {
  const client = useQueryClient();
  return useMutation({
    gcTime: 0,
    mutationFn: (proof: Proof) => postForCodes("recovery-codes", proof),
    onSuccess: (codes) => {
      onCodes(codes);
      return client.invalidateQueries({ queryKey: STATUS_KEY });
    },
  });
}
