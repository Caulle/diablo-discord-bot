import {
  Activity,
  Bot,
  CheckCircle2,
  PlusCircle,
  LogIn,
  LogOut,
  MessageSquareText,
  Server,
  ServerCog,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  UserRound,
} from "lucide-react";
import { useEffect, useState } from "react";

import {
  completeDiscordLogin,
  getAuthConfig,
  getBotStatus,
  getCurrentUser,
  getGuild,
  getGuildLogSettings,
  getGuildResources,
  getGuildSettings,
  getGuilds,
  getHealth,
  getPokemonSettings,
  patchGuildLogSettings,
  patchGuildSettings,
  patchPokemonSettings,
  logout,
  startDiscordLogin,
  type AuthConfigResponse,
  type DiscordChannel,
  type DiscordRole,
  type AuthMeResponse,
  type DashboardGuild,
  type GuildSettings,
  type LogSettings,
  type PokemonSettings,
} from "./api/client";
import "./styles.css";

type BotAvailability = "online" | "offline";

type AuthState =
  | { status: "loading" }
  | { status: "ready"; auth: AuthMeResponse; config: AuthConfigResponse }
  | { status: "error"; message: string };

type GuildState =
  | { status: "idle" }
  | { status: "loading" }
  | {
      status: "ready";
      guilds: DashboardGuild[];
      botLookupConfigured: boolean;
      totalUserManageable: number;
    }
  | { status: "error"; message: string };

type SelectedGuildState =
  | { status: "idle" }
  | { status: "loading"; guildId: string }
  | { status: "ready"; guild: DashboardGuild }
  | { status: "error"; guildId: string; message: string };

type SettingsState =
  | { status: "idle" }
  | { status: "loading" }
  | {
      status: "ready";
      settings: GuildSettings;
      logs: LogSettings;
      pokemon: PokemonSettings;
      channels: DiscordChannel[];
      roles: DiscordRole[];
    }
  | {
      status: "saving";
      settings: GuildSettings;
      logs: LogSettings;
      pokemon: PokemonSettings;
      channels: DiscordChannel[];
      roles: DiscordRole[];
    }
  | { status: "error"; message: string };

type SettingsForm = {
  prefix: string;
  commandChannelId: string;
  logChannelId: string;
  autoRoleId: string;
  djRoleId: string;
  pokemonSpawnChannelId: string;
  pokemonCheckIntervalSeconds: string;
  pokemonBaseSpawnChance: string;
  pokemonSpawnChanceIncrement: string;
  pokemonMinSecondsBetweenSpawns: string;
  pokemonCaptureWindowSeconds: string;
};

type SettingsTab = "general" | "logs" | "automation";

function buildChannelOptions(
  channels: DiscordChannel[],
  configuredId: string,
): Array<DiscordChannel & { unavailable?: boolean }> {
  if (!configuredId || channels.some((channel) => channel.id === configuredId)) {
    return channels;
  }

  return [
    {
      id: configuredId,
      name: `configurado anteriormente (${configuredId})`,
      type: 0,
      unavailable: true,
    },
    ...channels,
  ];
}

function buildRoleOptions(
  roles: DiscordRole[],
  configuredId: string,
): Array<DiscordRole & { unavailable?: boolean }> {
  const selectableRoles = roles.filter((role) => !role.is_default);

  if (!configuredId || selectableRoles.some((role) => role.id === configuredId)) {
    return selectableRoles;
  }

  return [
    {
      id: configuredId,
      is_default: false,
      managed: false,
      name: `configurado anteriormente (${configuredId})`,
      position: 0,
      unavailable: true,
    },
    ...selectableRoles,
  ];
}

const sprintItems = [
  "Base FastAPI",
  "React + Vite",
  "CORS configurado",
  "Health check",
  "Sessao segura",
];

const authTicketCompletions = new Map<string, Promise<AuthMeResponse>>();

function completeAuthTicket(ticket: string): Promise<AuthMeResponse> {
  const existingCompletion = authTicketCompletions.get(ticket);
  if (existingCompletion) {
    return existingCompletion;
  }

  const completion = completeDiscordLogin(ticket);
  authTicketCompletions.set(ticket, completion);
  return completion;
}

function App() {
  const [botAvailability, setBotAvailability] = useState<BotAvailability>("offline");
  const [authState, setAuthState] = useState<AuthState>({ status: "loading" });
  const [guildState, setGuildState] = useState<GuildState>({ status: "idle" });
  const [authError, setAuthError] = useState<string | null>(null);
  const [selectedGuildState, setSelectedGuildState] = useState<SelectedGuildState>({
    status: "idle",
  });
  const [settingsState, setSettingsState] = useState<SettingsState>({ status: "idle" });
  const [settingsForm, setSettingsForm] = useState<SettingsForm>({
    autoRoleId: "",
    commandChannelId: "",
    djRoleId: "",
    logChannelId: "",
    pokemonBaseSpawnChance: "10",
    pokemonCaptureWindowSeconds: "180",
    pokemonCheckIntervalSeconds: "300",
    pokemonMinSecondsBetweenSpawns: "900",
    pokemonSpawnChannelId: "",
    pokemonSpawnChanceIncrement: "5",
    prefix: "",
  });
  const [logEventOverrides, setLogEventOverrides] = useState<Record<string, boolean>>({});
  const [settingsTab, setSettingsTab] = useState<SettingsTab>("general");
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams(window.location.search);
    const authErrorCode = params.get("auth_error");
    const authErrorDescription = params.get("auth_error_description");
    const authTicket = params.get("auth_ticket");

    if (authErrorCode) {
      setAuthError(authErrorDescription ?? authErrorCode);
      window.history.replaceState({}, document.title, window.location.pathname);
    }

    const authPromise = authTicket
      ? completeAuthTicket(authTicket).finally(() => {
          window.history.replaceState({}, document.title, window.location.pathname);
        })
      : getCurrentUser();

    Promise.all([
      getHealth(),
      getBotStatus().catch(() => ({ status: "offline" as const })),
      getAuthConfig(),
      authPromise,
    ])
      .then(([, botStatus, config, auth]) => {
        if (active) {
          setBotAvailability(botStatus.status);
          setAuthState({ status: "ready", auth, config });
        }
      })
      .catch((error: unknown) => {
        if (active) {
          const message = error instanceof Error ? error.message : "Falha ao consultar a API";
          setBotAvailability("offline");
          setAuthState({ status: "error", message });
        }
      });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;

    if (authState.status !== "ready" || !authState.auth.authenticated) {
      setGuildState({ status: "idle" });
      setSelectedGuildState({ status: "idle" });
      setSettingsState({ status: "idle" });
      return;
    }

    setGuildState({ status: "loading" });
    getGuilds()
      .then((result) => {
        if (active) {
          setGuildState({
            status: "ready",
            guilds: result.guilds,
            botLookupConfigured: result.bot_lookup_configured,
            totalUserManageable: result.total_user_manageable,
          });
          setSelectedGuildState((current) => {
            if (current.status !== "ready") {
              return result.guilds[0]
                ? { status: "ready", guild: result.guilds[0] }
                : { status: "idle" };
            }

            return result.guilds.some((guild) => guild.id === current.guild.id)
              ? current
              : { status: "idle" };
          });
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setGuildState({
            status: "error",
            message: error instanceof Error ? error.message : "Falha ao carregar servidores",
          });
        }
      });

    return () => {
      active = false;
    };
  }, [authState]);

  const handleLogout = async () => {
    const auth = await logout();
    if (authState.status === "ready") {
      setAuthState({ ...authState, auth });
      setGuildState({ status: "idle" });
      setSelectedGuildState({ status: "idle" });
      setSettingsState({ status: "idle" });
    }
  };

  const handleSelectGuild = async (guildId: string) => {
    setSelectedGuildState({ status: "loading", guildId });

    try {
      const guild = await getGuild(guildId);
      setSelectedGuildState({ status: "ready", guild });
    } catch (error) {
      setSelectedGuildState({
        status: "error",
        guildId,
        message: error instanceof Error ? error.message : "Falha ao selecionar servidor",
      });
    }
  };

  useEffect(() => {
    let active = true;

    if (selectedGuildState.status !== "ready") {
      setSettingsState({ status: "idle" });
      setSaveMessage(null);
      return;
    }

    setSettingsState({ status: "loading" });
    setSaveMessage(null);
    Promise.all([
      getGuildSettings(selectedGuildState.guild.id),
      getGuildResources(selectedGuildState.guild.id),
      getGuildLogSettings(selectedGuildState.guild.id),
      getPokemonSettings(selectedGuildState.guild.id),
    ])
      .then(([settings, resources, logs, pokemon]) => {
        if (!active) {
          return;
        }

        setSettingsState({
          status: "ready",
          settings,
          logs,
          pokemon,
          channels: resources.channels,
          roles: resources.roles,
        });
        setSettingsForm({
          autoRoleId: settings.auto_role_id ? String(settings.auto_role_id) : "",
          commandChannelId: settings.command_channel_id ? String(settings.command_channel_id) : "",
          djRoleId: settings.dj_role_id ? String(settings.dj_role_id) : "",
          logChannelId: settings.log_channel_id ? String(settings.log_channel_id) : "",
          pokemonBaseSpawnChance: String(pokemon.base_spawn_chance),
          pokemonCaptureWindowSeconds: String(pokemon.capture_window_seconds),
          pokemonCheckIntervalSeconds: String(pokemon.check_interval_seconds),
          pokemonMinSecondsBetweenSpawns: String(pokemon.min_seconds_between_spawns),
          pokemonSpawnChannelId: pokemon.spawn_channel_id ? String(pokemon.spawn_channel_id) : "",
          pokemonSpawnChanceIncrement: String(pokemon.spawn_chance_increment),
          prefix: settings.prefix,
        });
        setLogEventOverrides(
          Object.fromEntries(logs.events.map((event) => [event.key, event.enabled])),
        );
      })
      .catch((error: unknown) => {
        if (active) {
          setSettingsState({
            status: "error",
            message: error instanceof Error ? error.message : "Falha ao carregar configuracoes",
          });
        }
      });

    return () => {
      active = false;
    };
  }, [selectedGuildState]);

  const handleSaveSettings = async () => {
    if (selectedGuildState.status !== "ready" || settingsState.status !== "ready") {
      return;
    }

    setSettingsState({ ...settingsState, status: "saving" });
    setSaveMessage(null);
    try {
      const [updated, updatedLogs, updatedPokemon] = await Promise.all([
        patchGuildSettings(selectedGuildState.guild.id, {
        auto_role_id: settingsForm.autoRoleId || null,
        clear_auto_role: !settingsForm.autoRoleId,
        clear_command_channel: !settingsForm.commandChannelId,
        clear_dj_role: !settingsForm.djRoleId,
        clear_log_channel: !settingsForm.logChannelId,
        command_channel_id: settingsForm.commandChannelId || null,
        dj_role_id: settingsForm.djRoleId || null,
        log_channel_id: settingsForm.logChannelId || null,
        prefix: settingsForm.prefix,
        }),
        patchGuildLogSettings(selectedGuildState.guild.id, logEventOverrides),
        patchPokemonSettings(selectedGuildState.guild.id, {
          base_spawn_chance: Number(settingsForm.pokemonBaseSpawnChance),
          capture_window_seconds: Number(settingsForm.pokemonCaptureWindowSeconds),
          check_interval_seconds: Number(settingsForm.pokemonCheckIntervalSeconds),
          clear_spawn_channel: !settingsForm.pokemonSpawnChannelId,
          min_seconds_between_spawns: Number(settingsForm.pokemonMinSecondsBetweenSpawns),
          spawn_channel_id: settingsForm.pokemonSpawnChannelId || null,
          spawn_chance_increment: Number(settingsForm.pokemonSpawnChanceIncrement),
        }),
      ]);

      setSettingsState({
        status: "ready",
        settings: updated,
        logs: updatedLogs,
        pokemon: updatedPokemon,
        channels: settingsState.channels,
        roles: settingsState.roles,
      });
      setSaveMessage("Configuracoes salvas com sucesso.");
    } catch (error) {
      setSettingsState({
        status: "error",
        message: error instanceof Error ? error.message : "Falha ao salvar configuracoes",
      });
      setSaveMessage(null);
    }
  };

  const authReady = authState.status === "ready";
  const commandChannelOptions =
    settingsState.status === "ready" || settingsState.status === "saving"
      ? buildChannelOptions(settingsState.channels, settingsForm.commandChannelId)
      : [];
  const logChannelOptions =
    settingsState.status === "ready" || settingsState.status === "saving"
      ? buildChannelOptions(settingsState.channels, settingsForm.logChannelId)
      : [];
  const pokemonSpawnChannelOptions =
    settingsState.status === "ready" || settingsState.status === "saving"
      ? buildChannelOptions(settingsState.channels, settingsForm.pokemonSpawnChannelId)
      : [];
  const autoRoleOptions =
    settingsState.status === "ready" || settingsState.status === "saving"
      ? buildRoleOptions(settingsState.roles, settingsForm.autoRoleId)
      : [];
  const djRoleOptions =
    settingsState.status === "ready" || settingsState.status === "saving"
      ? buildRoleOptions(settingsState.roles, settingsForm.djRoleId)
      : [];
  const selectedCommandChannel = commandChannelOptions.find(
    (channel) => channel.id === settingsForm.commandChannelId,
  );
  const selectedLogChannel = logChannelOptions.find(
    (channel) => channel.id === settingsForm.logChannelId,
  );
  const selectedPokemonChannel = pokemonSpawnChannelOptions.find(
    (channel) => channel.id === settingsForm.pokemonSpawnChannelId,
  );
  const selectedAutoRole = autoRoleOptions.find((role) => role.id === settingsForm.autoRoleId);
  const selectedDjRole = djRoleOptions.find((role) => role.id === settingsForm.djRoleId);
  const logGroups =
    settingsState.status === "ready" || settingsState.status === "saving"
      ? settingsState.logs.events.reduce<Record<string, LogSettings["events"]>>(
          (groups, event) => {
            const current = groups[event.category] ?? [];
            groups[event.category] = [...current, event];
            return groups;
          },
          {},
        )
      : {};
  const loginDisabled = !authReady || !authState.config.discord_login_available;
  const currentUser = authReady && authState.auth.authenticated ? authState.auth.user : null;
  const authConfig = authReady ? authState.config : null;
  const missingClientSecret = authConfig && !authConfig.discord_client_secret_configured;
  const botInviteUrl = authConfig?.discord_bot_invite_url ?? null;
  const currentUserName = currentUser?.global_name ?? currentUser?.username;

  return (
    <main className="shell">
      <header className="app-header">
        <div className="app-title">
          <div className="app-icon">
            <Bot size={22} aria-hidden="true" />
          </div>
          <div>
            <p className="eyebrow">Painel Diablo</p>
            <h1>Dashboard do bot</h1>
            <p className="muted">
              Gerencie servidores, logs, automacoes, musica e modulos do bot.
            </p>
          </div>
        </div>

        <div className="status-panel compact-status bot-status-card" aria-live="polite">
          <div className="header-status-row">
            <div className="status-heading">
              <Activity size={20} aria-hidden="true" />
              <span>Status do bot</span>
            </div>

            <strong className="bot-status-value" data-status={botAvailability}>
              {botAvailability}
            </strong>
          </div>

          <div className="header-auth-area">
            {currentUser ? (
              <div className="session-control">
                <span className="session-user" title={currentUserName}>
                  <UserRound size={18} aria-hidden="true" />
                  {currentUserName}
                </span>
                <button className="logout-control" type="button" onClick={handleLogout}>
                  <LogOut size={18} aria-hidden="true" />
                  Sair
                </button>
              </div>
            ) : (
              <button
                className="primary-button login-control"
                type="button"
                onClick={startDiscordLogin}
                disabled={loginDisabled}
                title={
                  authReady && !authState.config.discord_login_available
                    ? "Configure DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET e DISCORD_REDIRECT_URI"
                    : "Entrar com Discord"
                }
              >
                <LogIn size={18} aria-hidden="true" />
                Entrar com Discord
              </button>
            )}

            {authState.status === "loading" && (
              <span className="header-auth-message">Verificando sessao...</span>
            )}
            {authState.status === "error" && (
              <span className="header-auth-message error">{authState.message}</span>
            )}
            {authError && (
              <span className="header-auth-message error">Falha no login Discord: {authError}</span>
            )}
            {missingClientSecret && (
              <span className="header-auth-message">OAuth incompleto no backend.</span>
            )}
          </div>
        </div>
      </header>

      <section className="module-grid" aria-label="Fundacao do painel">
        {sprintItems.map((item) => (
          <article className="module-card" key={item}>
            <ShieldCheck size={22} aria-hidden="true" />
            <span>{item}</span>
          </article>
        ))}
      </section>

      <section className="guild-section" aria-label="Servidores administraveis">
        <div className="section-heading">
          <div>
            <div className="status-heading">
              <Server size={20} aria-hidden="true" />
              <span>Servidores administraveis</span>
            </div>
            <p className="muted">
              Aparecem aqui apenas servidores onde voce pode gerenciar e onde o bot esta presente.
            </p>
          </div>
        </div>

        {!currentUser && (
          <div className="empty-state">
            <ShieldCheck size={24} aria-hidden="true" />
            <p>Entre com Discord para carregar seus servidores.</p>
          </div>
        )}

        {currentUser && guildState.status === "loading" && (
          <div className="empty-state">
            <Activity size={24} aria-hidden="true" />
            <p>Carregando servidores...</p>
          </div>
        )}

        {currentUser && guildState.status === "error" && (
          <div className="empty-state error-state">
            <p>{guildState.message}</p>
          </div>
        )}

        {currentUser &&
          guildState.status === "ready" &&
          !guildState.botLookupConfigured &&
          guildState.totalUserManageable > 0 && (
            <div className="empty-state">
              <ServerCog size={24} aria-hidden="true" />
              <p>Configure DISCORD_BOT_TOKEN para cruzar seus servidores com os do bot.</p>
            </div>
          )}

        {currentUser &&
          guildState.status === "ready" &&
          guildState.botLookupConfigured &&
          guildState.guilds.length === 0 &&
          !botInviteUrl && (
            <div className="empty-state">
              <ServerCog size={24} aria-hidden="true" />
              <p>Nenhum servidor administravel encontrado para esta conta.</p>
            </div>
          )}

        {currentUser &&
          guildState.status === "ready" &&
          !guildState.botLookupConfigured &&
          guildState.totalUserManageable === 0 && (
          <div className="empty-state">
            <ServerCog size={24} aria-hidden="true" />
            <p>Nenhum servidor administravel encontrado para esta conta.</p>
          </div>
        )}

        {guildState.status === "ready" && (guildState.guilds.length > 0 || botInviteUrl) && (
          <div className="guild-grid">
            {guildState.guilds.map((guild) => (
              <button
                className="guild-card"
                data-selected={
                  selectedGuildState.status === "ready" &&
                  selectedGuildState.guild.id === guild.id
                }
                key={guild.id}
                onClick={() => void handleSelectGuild(guild.id)}
                type="button"
              >
                <div className="guild-icon">{guild.name.slice(0, 1).toUpperCase()}</div>
                <div>
                  <h3>{guild.name}</h3>
                  <p>{guild.owner ? "Proprietario" : "Permissao administrativa"}</p>
                </div>
                <CheckCircle2 size={20} aria-label="Bot presente" />
              </button>
            ))}
            {botInviteUrl && (
              <a
                className="guild-card guild-invite-card"
                href={botInviteUrl}
                rel="noreferrer"
                target="_blank"
              >
                <div className="guild-icon invite-icon">
                  <PlusCircle size={24} aria-hidden="true" />
                </div>
                <div>
                  <h3>Adicionar bot</h3>
                  <p>Convidar para outro servidor</p>
                </div>
                <Bot size={20} aria-label="Adicionar bot" />
              </a>
            )}
          </div>
        )}

        {selectedGuildState.status === "loading" && (
          <div className="guild-detail">
            <Activity size={22} aria-hidden="true" />
            <p>Carregando servidor selecionado...</p>
          </div>
        )}

        {selectedGuildState.status === "error" && (
          <div className="guild-detail error-state">
            <p>{selectedGuildState.message}</p>
          </div>
        )}

        {selectedGuildState.status === "ready" && (
          <div className="guild-detail">
            <div className="guild-icon">{selectedGuildState.guild.name.slice(0, 1).toUpperCase()}</div>
            <div>
              <h3>{selectedGuildState.guild.name}</h3>
              <p>
                Servidor validado para configuracoes. A proxima sprint abre logs,
                boas-vindas e autorole aqui.
              </p>
            </div>
          </div>
        )}

        {settingsState.status === "loading" && (
          <div className="empty-state">
            <Activity size={24} aria-hidden="true" />
            <p>Carregando configuracoes do servidor...</p>
          </div>
        )}

        {settingsState.status === "error" && (
          <div className="empty-state error-state">
            <p>{settingsState.message}</p>
          </div>
        )}

        {(settingsState.status === "ready" || settingsState.status === "saving") && (
          <form
            className="settings-form"
            onSubmit={(event) => {
              event.preventDefault();
              void handleSaveSettings();
            }}
          >
            <div className="settings-header">
              <div>
                <h2>Configuracoes do servidor</h2>
                <p>
                  Ajuste os pontos principais que o bot ja usa no servidor selecionado.
                </p>
              </div>
              <div className="settings-summary" aria-label="Resumo das configuracoes">
                <span>{settingsForm.prefix || "d_"}</span>
                <span>{selectedCommandChannel ? `#${selectedCommandChannel.name}` : "Comandos livres"}</span>
                <span>{selectedLogChannel ? `#${selectedLogChannel.name}` : "Logs off"}</span>
                <span>{selectedPokemonChannel ? `Pokemon: #${selectedPokemonChannel.name}` : "Pokemon off"}</span>
                <span>{selectedAutoRole ? selectedAutoRole.name : "Autorole off"}</span>
                <span>{selectedDjRole ? `DJ: ${selectedDjRole.name}` : "DJ off"}</span>
              </div>
            </div>

            <div className="settings-tabs" role="tablist" aria-label="Configuracoes">
              <button
                aria-selected={settingsTab === "general"}
                onClick={() => setSettingsTab("general")}
                role="tab"
                type="button"
              >
                <SlidersHorizontal size={18} aria-hidden="true" />
                Geral
              </button>
              <button
                aria-selected={settingsTab === "logs"}
                onClick={() => setSettingsTab("logs")}
                role="tab"
                type="button"
              >
                <MessageSquareText size={18} aria-hidden="true" />
                Logs
              </button>
              <button
                aria-selected={settingsTab === "automation"}
                onClick={() => setSettingsTab("automation")}
                role="tab"
                type="button"
              >
                <Sparkles size={18} aria-hidden="true" />
                Automacao
              </button>
            </div>

            {settingsTab === "general" && (
              <div className="settings-pane" role="tabpanel">
                <label>
                  Prefixo
                  <input
                    maxLength={5}
                    onChange={(event) =>
                      setSettingsForm({ ...settingsForm, prefix: event.target.value })
                    }
                    value={settingsForm.prefix}
                  />
                </label>

                <label>
                  Canal de comandos
                  <select
                    onChange={(event) =>
                      setSettingsForm({ ...settingsForm, commandChannelId: event.target.value })
                    }
                    value={settingsForm.commandChannelId}
                  >
                    <option value="">Sem restricao</option>
                    {commandChannelOptions.map((channel) => (
                      <option key={channel.id} value={channel.id}>
                        {channel.unavailable ? channel.name : `#${channel.name}`}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  Canal de spawn Pokemon
                  <select
                    onChange={(event) =>
                      setSettingsForm({ ...settingsForm, pokemonSpawnChannelId: event.target.value })
                    }
                    value={settingsForm.pokemonSpawnChannelId}
                  >
                    <option value="">Desativado</option>
                    {pokemonSpawnChannelOptions.map((channel) => (
                      <option key={channel.id} value={channel.id}>
                        {channel.unavailable ? channel.name : `#${channel.name}`}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  Verificacao de spawn (segundos)
                  <input
                    min={60}
                    max={86400}
                    onChange={(event) =>
                      setSettingsForm({
                        ...settingsForm,
                        pokemonCheckIntervalSeconds: event.target.value,
                      })
                    }
                    type="number"
                    value={settingsForm.pokemonCheckIntervalSeconds}
                  />
                </label>

                <label>
                  Chance base de spawn (%)
                  <input
                    min={0}
                    max={100}
                    onChange={(event) =>
                      setSettingsForm({ ...settingsForm, pokemonBaseSpawnChance: event.target.value })
                    }
                    type="number"
                    value={settingsForm.pokemonBaseSpawnChance}
                  />
                </label>

                <label>
                  Aumento por verificacao sem spawn (%)
                  <input
                    min={0}
                    max={100}
                    onChange={(event) =>
                      setSettingsForm({
                        ...settingsForm,
                        pokemonSpawnChanceIncrement: event.target.value,
                      })
                    }
                    type="number"
                    value={settingsForm.pokemonSpawnChanceIncrement}
                  />
                </label>

                <label>
                  Intervalo minimo entre spawns (segundos)
                  <input
                    min={0}
                    max={86400}
                    onChange={(event) =>
                      setSettingsForm({
                        ...settingsForm,
                        pokemonMinSecondsBetweenSpawns: event.target.value,
                      })
                    }
                    type="number"
                    value={settingsForm.pokemonMinSecondsBetweenSpawns}
                  />
                </label>

                <label>
                  Janela de captura (segundos)
                  <input
                    min={15}
                    max={3600}
                    onChange={(event) =>
                      setSettingsForm({
                        ...settingsForm,
                        pokemonCaptureWindowSeconds: event.target.value,
                      })
                    }
                    type="number"
                    value={settingsForm.pokemonCaptureWindowSeconds}
                  />
                </label>
              </div>
            )}

            {settingsTab === "logs" && (
              <div className="settings-pane" role="tabpanel">
                <label>
                  Canal de logs
                  <select
                    onChange={(event) =>
                      setSettingsForm({ ...settingsForm, logChannelId: event.target.value })
                    }
                    value={settingsForm.logChannelId}
                  >
                    <option value="">Desativado</option>
                    {logChannelOptions.map((channel) => (
                      <option key={channel.id} value={channel.id}>
                        {channel.unavailable ? channel.name : `#${channel.name}`}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="log-settings-table">
                  {Object.entries(logGroups).map(([category, events]) => (
                    <fieldset key={category}>
                      <legend>{category}</legend>
                      <div className="log-event-grid">
                        {events.map((event) => (
                          <label className="toggle-row" key={event.key}>
                            <input
                              checked={logEventOverrides[event.key] ?? event.enabled}
                              onChange={(inputEvent) =>
                                setLogEventOverrides({
                                  ...logEventOverrides,
                                  [event.key]: inputEvent.target.checked,
                                })
                              }
                              type="checkbox"
                            />
                            <span>{event.label}</span>
                          </label>
                        ))}
                      </div>
                    </fieldset>
                  ))}
                </div>
              </div>
            )}

            {settingsTab === "automation" && (
              <div className="settings-pane" role="tabpanel">
                <label>
                  Autorole
                  <select
                    onChange={(event) =>
                      setSettingsForm({ ...settingsForm, autoRoleId: event.target.value })
                    }
                    value={settingsForm.autoRoleId}
                  >
                    <option value="">Desativado</option>
                    {autoRoleOptions.map((role) => (
                      <option key={role.id} value={role.id}>
                        {role.managed ? `${role.name} (gerenciado)` : role.name}
                      </option>
                    ))}
                  </select>
                </label>

                <label>
                  Cargo de DJ
                  <select
                    onChange={(event) =>
                      setSettingsForm({ ...settingsForm, djRoleId: event.target.value })
                    }
                    value={settingsForm.djRoleId}
                  >
                    <option value="">Desativado</option>
                    {djRoleOptions.map((role) => (
                      <option key={role.id} value={role.id}>
                        {role.managed ? `${role.name} (gerenciado)` : role.name}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            )}

            <div className="settings-actions">
              {saveMessage && <p className="success">{saveMessage}</p>}
              <button className="primary-button" disabled={settingsState.status === "saving"} type="submit">
                {settingsState.status === "saving" ? "Salvando..." : "Salvar configuracoes"}
              </button>
            </div>
          </form>
        )}
      </section>

      <footer className="app-footer">
        <div>
          <strong>Diablo Dashboard</strong>
          <span>Operacao do bot por servidor</span>
        </div>
        <div className="footer-meta" aria-label="Estado do painel">
          <span>Sprint 6</span>
          <span>{botAvailability}</span>
          <span>{currentUser ? "sessao Discord ativa" : "aguardando login"}</span>
        </div>
      </footer>
    </main>
  );
}

export default App;
