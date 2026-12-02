"use client";

import React from "react";
import { LLMCredentialsManager } from "../../../components/features/settings/llm-credentials-manager";
import { useAuth } from "../../../lib/auth-context";
import { FeatureDisabledNotice } from "../../../components/features/settings/feature-disabled-notice";
import { isAiCopilotEnabled } from "../../../lib/features";

export default function LLMCredentialsPage() {
  const { accessToken, user } = useAuth();

  if (!isAiCopilotEnabled()) {
    return (
      <FeatureDisabledNotice
        title="Claves de IA no disponibles"
        description="Las credenciales de proveedores de IA solo se usan con el copiloto, que está desactivado en esta instalación."
      />
    );
  }

  return (
    <div className="flex flex-col h-full p-6 overflow-y-auto">
      <div className="max-w-3xl w-full mx-auto">
        <LLMCredentialsManager authToken={accessToken ?? undefined} userRole={user?.role} />
      </div>
    </div>
  );
}
