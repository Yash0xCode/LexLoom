"use client";

import { useState, useCallback } from "react";
import { uploadEvidence } from "@/lib/api";
import type { EvidenceResponse } from "@/lib/types";

const ACCEPTED_TYPES = [
  "application/pdf",
  "image/png",
  "image/jpeg",
  "image/jpg",
  "text/plain",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
];

const MAX_SIZE_MB = 25;

interface UseFileUploadReturn {
  upload: (caseId: string, file: File) => Promise<EvidenceResponse>;
  isUploading: boolean;
  error: string | null;
  result: EvidenceResponse | null;
  reset: () => void;
  validate: (file: File) => string | null;
}

export function useFileUpload(): UseFileUploadReturn {
  const [isUploading, setIsUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<EvidenceResponse | null>(null);

  const validate = useCallback((file: File): string | null => {
    if (!ACCEPTED_TYPES.includes(file.type)) {
      return `Unsupported file type: ${file.type || "unknown"}. Accepted: PDF, DOCX, TXT, PNG, JPG.`;
    }
    if (file.size > MAX_SIZE_MB * 1024 * 1024) {
      return `File too large (${(file.size / 1024 / 1024).toFixed(1)}MB). Max: ${MAX_SIZE_MB}MB.`;
    }
    return null;
  }, []);

  const upload = useCallback(
    async (caseId: string, file: File): Promise<EvidenceResponse> => {
      const validationError = validate(file);
      if (validationError) {
        setError(validationError);
        throw new Error(validationError);
      }

      setIsUploading(true);
      setError(null);

      try {
        const res = await uploadEvidence(caseId, file);
        setResult(res);
        setIsUploading(false);
        return res;
      } catch (err) {
        setIsUploading(false);
        const msg =
          err instanceof Error ? err.message : "Upload failed";
        setError(msg);
        throw err;
      }
    },
    [validate],
  );

  const reset = useCallback(() => {
    setIsUploading(false);
    setError(null);
    setResult(null);
  }, []);

  return { upload, isUploading, error, result, reset, validate };
}
