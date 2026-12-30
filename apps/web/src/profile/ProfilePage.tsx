import type { Profile, ProfileRequest } from "@tarn/api-client";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { api, errorMessage } from "../api";
import { ProfileForm } from "./ProfileForm";
import { ProfileResults } from "./ProfileResults";

/** Measures the elevation along a path. Sends the form, and shows the profile that comes back. */
export function ProfilePage() {
  // Kept apart from the request, so the last profile stays up while the next one loads.
  const [profile, setProfile] = useState<Profile | null>(null);
  const request = useMutation({
    mutationFn: async (body: ProfileRequest) => {
      const { data, error } = await api.POST("/api/profiles", { body });
      if (!data) throw new Error(errorMessage(error));
      return data;
    },
    onSuccess: setProfile,
    onError: () => {
      setProfile(null);
    },
  });

  return (
    <>
      <main className="panel">
        <h2>Terrain profile</h2>
        <ProfileForm
          isPending={request.isPending}
          error={request.error?.message}
          onSubmit={request.mutate}
        />
      </main>
      {profile && (
        <ProfileResults profile={profile} isStale={request.isPending} />
      )}
    </>
  );
}
