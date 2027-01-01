import type { Profile, ProfileRequest } from "@tarn/api-client";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { api, unwrap } from "../api";
import { ProfileForm } from "./ProfileForm";
import { ProfileResults } from "./ProfileResults";

/** Measures the elevation along a path. Sends the form, and shows the profile that comes back. */
export function ProfilePage() {
  // Kept apart from the request, so the last profile stays up while the next one loads.
  const [profile, setProfile] = useState<Profile | null>(null);
  const request = useMutation({
    mutationFn: (body: ProfileRequest) =>
      unwrap(api.POST("/api/profiles", { body })),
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
