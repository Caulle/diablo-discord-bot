const configuredApiBaseUrl = import.meta.env.VITE_API_BASE_URL || "";
const API_BASE_URL =
  configuredApiBaseUrl === "__SAME_ORIGIN__" ? "" : configuredApiBaseUrl;
const DASHBOARD_SESSION_STORAGE_KEY = "discord_bot_dashboard_session";

function getDashboardSessionKey(): string | null {
  return window.localStorage.getItem(DASHBOARD_SESSION_STORAGE_KEY);
}

function setDashboardSessionKey(sessionKey: string | null | undefined) {
  if (sessionKey) {
    window.localStorage.setItem(DASHBOARD_SESSION_STORAGE_KEY, sessionKey);
    return;
  }

  window.localStorage.removeItem(DASHBOARD_SESSION_STORAGE_KEY);
}

export class ApiError extends Error {
  status: number;

  constructor(status: number) {
    const message =
      status === 401
        ? "Sessao expirada. Entre com Discord novamente."
        : `API respondeu com status ${status}`;
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function assertResponseOk(response: Response) {
  if (response.ok) {
    return;
  }

  if (response.status === 401) {
    setDashboardSessionKey(null);
  }

  throw new ApiError(response.status);
}

function authHeaders(extraHeaders?: HeadersInit): HeadersInit {
  const sessionKey = getDashboardSessionKey();
  return {
    ...extraHeaders,
    ...(sessionKey ? { "X-Dashboard-Session": sessionKey } : {}),
  };
}

export type HealthResponse = {
  status: string;
  service: string;
  environment: string;
  timestamp: string;
};

export type BotStatusResponse = {
  status: "online" | "offline";
};

export async function getHealth(): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE_URL}/health`, {
    credentials: "include",
  });

  await assertResponseOk(response);

  return response.json() as Promise<HealthResponse>;
}

export async function getBotStatus(): Promise<BotStatusResponse> {
  const response = await fetch(`${API_BASE_URL}/bot/status`, {
    credentials: "include",
  });

  await assertResponseOk(response);

  return response.json() as Promise<BotStatusResponse>;
}

export type DiscordUser = {
  id: string;
  username: string;
  discriminator?: string | null;
  global_name?: string | null;
  avatar?: string | null;
};

export type AuthMeResponse = {
  authenticated: boolean;
  user: DiscordUser | null;
  dashboard_session_key?: string | null;
};

export type AuthConfigResponse = {
  discord_login_available: boolean;
  discord_client_id_configured: boolean;
  discord_client_secret_configured: boolean;
  discord_redirect_uri_configured: boolean;
  discord_bot_token_configured: boolean;
  discord_bot_invite_url: string | null;
};

export function startDiscordLogin() {
  const loginUrl = new URL(`${API_BASE_URL}/auth/discord/login`, window.location.origin);
  window.location.assign(loginUrl.toString());
}

export async function getAuthConfig(): Promise<AuthConfigResponse> {
  const response = await fetch(`${API_BASE_URL}/auth/config`, {
    credentials: "include",
  });

  await assertResponseOk(response);

  return response.json() as Promise<AuthConfigResponse>;
}

export async function getCurrentUser(): Promise<AuthMeResponse> {
  const response = await fetch(`${API_BASE_URL}/auth/me`, {
    credentials: "include",
    headers: authHeaders(),
  });

  await assertResponseOk(response);

  const auth = (await response.json()) as AuthMeResponse;
  setDashboardSessionKey(auth.dashboard_session_key);
  return auth;
}

export async function completeDiscordLogin(ticket: string): Promise<AuthMeResponse> {
  const response = await fetch(`${API_BASE_URL}/auth/complete`, {
    body: JSON.stringify({ ticket }),
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
    },
    method: "POST",
  });

  if (!response.ok) {
    await assertResponseOk(response);
  }

  const auth = (await response.json()) as AuthMeResponse;
  setDashboardSessionKey(auth.dashboard_session_key);
  return auth;
}

export async function logout(): Promise<AuthMeResponse> {
  const response = await fetch(`${API_BASE_URL}/auth/logout`, {
    credentials: "include",
    headers: authHeaders(),
    method: "POST",
  });

  setDashboardSessionKey(null);

  await assertResponseOk(response);

  return response.json() as Promise<AuthMeResponse>;
}

export type DashboardGuild = {
  id: string;
  name: string;
  icon: string | null;
  owner: boolean;
  permissions: string;
  can_manage: boolean;
  bot_present: boolean;
};

export type GuildListResponse = {
  guilds: DashboardGuild[];
  bot_lookup_configured: boolean;
  total_user_manageable: number;
};

export async function getGuilds(): Promise<GuildListResponse> {
  const response = await fetch(`${API_BASE_URL}/guilds`, {
    credentials: "include",
    headers: authHeaders(),
  });

  await assertResponseOk(response);

  return response.json() as Promise<GuildListResponse>;
}

export async function getGuild(guildId: string): Promise<DashboardGuild> {
  const response = await fetch(`${API_BASE_URL}/guilds/${guildId}`, {
    credentials: "include",
    headers: authHeaders(),
  });

  await assertResponseOk(response);

  return response.json() as Promise<DashboardGuild>;
}

export type GuildSettings = {
  guild_id: number;
  prefix: string;
  command_channel_id: string | null;
  log_channel_id: string | null;
  auto_role_id: string | null;
  dj_role_id: string | null;
  created_at: string | null;
};

export type DiscordChannel = {
  id: string;
  name: string;
  type: number;
};

export type DiscordRole = {
  id: string;
  name: string;
  position: number;
  managed: boolean;
  is_default: boolean;
};

export type GuildResources = {
  channels: DiscordChannel[];
  roles: DiscordRole[];
};

export type GuildSettingsPatch = {
  prefix?: string;
  command_channel_id?: string | null;
  log_channel_id?: string | null;
  auto_role_id?: string | null;
  dj_role_id?: string | null;
  clear_command_channel?: boolean;
  clear_log_channel?: boolean;
  clear_auto_role?: boolean;
  clear_dj_role?: boolean;
};

export type LogEventOption = {
  key: string;
  category: string;
  label: string;
  enabled: boolean;
};

export type LogSettings = {
  events: LogEventOption[];
};

export type PokemonSettings = {
  guild_id: number;
  spawn_channel_id: string | null;
  missed_spawn_cycles: number;
  last_spawned_at: number | null;
  check_interval_seconds: number;
  base_spawn_chance: number;
  spawn_chance_increment: number;
  min_seconds_between_spawns: number;
  capture_window_seconds: number;
};

export type PokemonSettingsPatch = {
  spawn_channel_id?: string | null;
  clear_spawn_channel?: boolean;
  check_interval_seconds?: number;
  base_spawn_chance?: number;
  spawn_chance_increment?: number;
  min_seconds_between_spawns?: number;
  capture_window_seconds?: number;
};

export async function getGuildSettings(guildId: string): Promise<GuildSettings> {
  const response = await fetch(`${API_BASE_URL}/guilds/${guildId}/settings`, {
    credentials: "include",
    headers: authHeaders(),
  });

  await assertResponseOk(response);

  return response.json() as Promise<GuildSettings>;
}

export async function getGuildLogSettings(guildId: string): Promise<LogSettings> {
  const response = await fetch(`${API_BASE_URL}/guilds/${guildId}/logs`, {
    credentials: "include",
    headers: authHeaders(),
  });

  await assertResponseOk(response);

  return response.json() as Promise<LogSettings>;
}

export async function patchGuildLogSettings(
  guildId: string,
  events: Record<string, boolean>,
): Promise<LogSettings> {
  const response = await fetch(`${API_BASE_URL}/guilds/${guildId}/logs`, {
    body: JSON.stringify({ events }),
    credentials: "include",
    headers: authHeaders({
      "Content-Type": "application/json",
    }),
    method: "PATCH",
  });

  await assertResponseOk(response);

  return response.json() as Promise<LogSettings>;
}

export async function getPokemonSettings(guildId: string): Promise<PokemonSettings> {
  const response = await fetch(`${API_BASE_URL}/guilds/${guildId}/pokemon`, {
    credentials: "include",
    headers: authHeaders(),
  });

  await assertResponseOk(response);

  return response.json() as Promise<PokemonSettings>;
}

export async function patchPokemonSettings(
  guildId: string,
  payload: PokemonSettingsPatch,
): Promise<PokemonSettings> {
  const response = await fetch(`${API_BASE_URL}/guilds/${guildId}/pokemon`, {
    body: JSON.stringify(payload),
    credentials: "include",
    headers: authHeaders({
      "Content-Type": "application/json",
    }),
    method: "PATCH",
  });

  await assertResponseOk(response);

  return response.json() as Promise<PokemonSettings>;
}

export async function patchGuildSettings(
  guildId: string,
  payload: GuildSettingsPatch,
): Promise<GuildSettings> {
  const response = await fetch(`${API_BASE_URL}/guilds/${guildId}/settings`, {
    body: JSON.stringify(payload),
    credentials: "include",
    headers: authHeaders({
      "Content-Type": "application/json",
    }),
    method: "PATCH",
  });

  await assertResponseOk(response);

  return response.json() as Promise<GuildSettings>;
}

export async function getGuildResources(guildId: string): Promise<GuildResources> {
  const response = await fetch(`${API_BASE_URL}/guilds/${guildId}/resources`, {
    credentials: "include",
    headers: authHeaders(),
  });

  await assertResponseOk(response);

  return response.json() as Promise<GuildResources>;
}
