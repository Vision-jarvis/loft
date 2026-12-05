// How every Pigeon MCP tool is shown in the panel, and which calls are LIVE (they act on Reddit).
// One catalog for the webview (window.PigeonTools) and for node tests (module.exports). tests/test_vscode_tools.py fails if this
// list and the tools `pigeon mcp` registers ever drift apart, so a new server tool can't ship as an anonymous grey card.
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PigeonTools = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  const n = x => (x == null ? '' : String(x));
  const who = i => (i.username ? `u/${String(i.username).replace(/^u\//, '')}` : '');
  const prof = i => (i.id != null ? `profile ${i.id}` : 'profile');
  const count = (a, w) => `${(a || []).length} ${w}${(a || []).length === 1 ? '' : 's'}`;

  // name: [icon, title(input), kind, arg(input)]
  //   kind: read (looks, changes nothing) | write (changes Pigeon's own state/queue, nothing leaves) | live (acts on Reddit)
  //         proxy (network identity) | fleet (several profiles) | setup (profile / extension lifecycle)
  const C = {
    // ---- start here
    playbooks: ['📚', () => 'Looking up playbooks', 'read'],
    playbook: ['📖', i => `Playbook: ${n(i.name).replace(/_/g, ' ')}`, 'read'],
    // ---- profiles
    profiles: ['🪪', () => 'Listing profiles', 'read'],
    profile_create: ['➕', i => `Creating profile ${n(i.name)}`, 'setup'],
    profile_start: ['🚀', i => `Starting ${prof(i)}`, 'setup'],
    profile_stop: ['⏹', i => `Stopping ${prof(i)}`, 'setup'],
    extension_status: ['🧩', () => 'Checking the Pigeon extension', 'read'],
    extension_install: ['🧩', () => 'Installing the Pigeon extension', 'setup'],
    // ---- network
    proxy_check: ['🛡', i => `Checking proxy on ${prof(i)}`, 'proxy'],
    proxy_open_loft: ['🌐', () => 'Opening Loft to add a proxy', 'proxy'],
    // ---- limits
    shared_limits: ['📊', () => 'Checking the shared DM / comment / post pool', 'read'],
    // ---- the agent
    agent_status: ['📡', i => `Agent status · ${prof(i)}`, 'read'],
    agent_wait: ['⏳', i => `Waiting on the agent · ${prof(i)}`, 'read'],
    agent_setup: ['🛠', i => `Setting up the product · ${prof(i)}`, 'write'],
    agent_run: ['🔎', i => `Agent run (${n(i.mode || 'find')}) · ${prof(i)}`, 'write'],
    agent_job: ['🧰', i => `Agent job: ${n(i.kind)} · ${prof(i)}`, 'write'],
    agent_ops: ['🗂', () => 'Listing agent operations', 'read'],
    agent_op: ['⚙️', i => `Agent op: ${n(i.op)} · ${prof(i)}`, 'write'],
    agent_stop: ['🛑', i => `Stopping the agent · ${prof(i)}`, 'write'],
    // ---- campaigns
    fleet: ['🛰', () => 'Campaign overview', 'fleet'],
    review_queue: ['🗳', () => 'Reviewing the queue', 'fleet'],
    profiles_start: ['🚀', i => `Starting ${count(i.ids, 'profile')}`, 'fleet'],
    profiles_stop: ['⏹', i => `Stopping ${count(i.ids, 'profile')}`, 'fleet'],
    fleet_dispatch: ['🎛', i => `Dispatching ${count(i.tasks, 'job')}`, 'fleet'],
    fleet_wait: ['⏳', () => 'Waiting for the fleet', 'fleet'],
    fleet_run: ['🛰', i => `Running ${n(i.mode || 'find')} on ${count(i.ids, 'profile')}`, 'fleet'],
    // ---- leads
    leads: ['👥', i => `Leads${i.status ? ` (${i.status})` : ''} · ${prof(i)}`, 'read'],
    lead_edit: ['✏️', i => `Editing the DM to ${who(i)}`, 'write', who],
    lead_approve: ['✅', i => `Approving the DM to ${who(i)}`, 'write', who],
    lead_skip: ['🚫', i => `Skipping ${who(i)}`, 'write', who],
    // ---- finding is Claude's job: it queues what it found
    leads_add: ['🎯', i => `Queuing ${count(i.leads, 'lead')} I found`, 'write'],
    // ---- engagement and conversations
    engagements: ['💬', i => `Replies and mentions · ${prof(i)}`, 'read'],
    engagement_skip: ['🚫', () => 'Skipping an engagement', 'write'],
    dm_engager: ['✉️', i => `Queueing a DM to an engager · ${prof(i)}`, 'write'],
    read_conversation: ['🧵', i => `Reading the conversation with ${who(i)}`, 'read', who],
    // ---- opportunities and posts
    opportunities: ['🎯', i => `Comment opportunities · ${prof(i)}`, 'read'],
    opportunity_add: ['➕', i => `Adding a comment draft${i.subreddit ? ` in r/${i.subreddit}` : ''}`, 'write'],
    opportunity_edit: ['✏️', () => 'Editing a comment draft', 'write'],
    opportunity_skip: ['🚫', () => 'Skipping a comment opportunity', 'write'],
    idea_add: ['💡', i => `Adding a post idea${i.subreddit ? ` for r/${i.subreddit}` : ''}`, 'write'],
    // ---- LIVE: these act on Reddit
    send_lead: ['✉️', i => `Sending the DM to ${who(i)}`, 'live', who],
    reply_dm: ['↩️', i => `Replying to ${who(i)}`, 'live', who],
    reply_engagement: ['↩️', () => 'Replying to a comment or mention', 'live'],
    post_comment: ['💬', () => 'Posting a comment', 'live'],
    submit_post: ['📝', () => 'Publishing a post', 'live'],
    // ---- direct tools (pigeon/mcp_server.py): live only when dry_run is false
    get_profile_status: ['🪪', () => 'Checking browser profile', 'read'],
    browse_reddit_feed: ['📰', i => `Browsing r/${i.subreddit || 'webdev'} (${i.sort || 'hot'})`, 'read'],
    read_reddit_thread: ['📖', () => 'Reading thread', 'read'],
    post_reddit_comment: ['💬', i => (i.dry_run === false ? 'Posting comment' : 'Drafting comment (dry run)'), 'direct'],
    send_reddit_dm: ['✉️', i => (i.dry_run === false ? `Sending DM to u/${n(i.recipient)}` : `Drafting DM to u/${n(i.recipient)} (dry run)`), 'direct', i => (i.recipient ? `u/${i.recipient}` : '')],
    configure_logging_sop: ['📋', i => `Logging preset: ${i.preset || 'standard'}`, 'write'],
    get_proof_screenshot: ['📸', () => 'Loading proof screenshot', 'read'],
    read_public_reddit: ['🔎', i => (i.subreddit ? `Public scan r/${i.subreddit}` : 'Public Reddit read'), 'read'],
  };

  // Jobs and ops that send, reply or publish. Anything else the agent runs only reads, grades and queues.
  const SENDING_JOBS = new Set(['send', 'post', 'replies', 'reply', 'reply_comment', 'submit']);
  const SENDING_MODES = new Set(['dm', 'full']);
  const jobLive = (kind, args) => SENDING_JOBS.has(kind) || (kind === 'run' && SENDING_MODES.has((args || {}).mode));

  const short = name => n(name).replace(/^mcp__pigeon__/, '');
  const isPigeon = name => n(name).startsWith('mcp__pigeon__');

  // Does this call act on Reddit? Decided by what the tool does, never by whether it happens to carry a dry_run flag.
  function isLive(name, input) {
    const s = short(name), i = input || {};
    const e = C[s];
    if (!e) return false;
    if (e[2] === 'live') return true;
    if (e[2] === 'direct') return i.dry_run === false;
    switch (s) {
      case 'agent_run': case 'fleet_run': return SENDING_MODES.has(i.mode);
      case 'agent_job': return jobLive(i.kind, i.args);
      case 'agent_op': return SENDING_JOBS.has(i.op);
      case 'fleet_dispatch': return (i.tasks || []).some(t => t && jobLive(t.kind, t.args));
      default: return false;
    }
  }

  function present(name, input) {
    const s = short(name), e = C[s], i = input || {};
    return {
      ico: e ? e[0] : isPigeon(name) ? '🕊' : '🔧',
      title: e ? e[1](i) : s.replace(/_/g, ' '),
      kind: e ? (e[2] === 'direct' ? 'live' : e[2]) : 'other',
      pigeon: isPigeon(name),
      live: isPigeon(name) && isLive(name, i),
      // a tool that could have been live but was a preview
      dry: isPigeon(name) && e && e[2] === 'direct' && i.dry_run !== false,
    };
  }

  // The short argument shown next to a card's title.
  function arg(name, input) {
    const e = C[short(name)];
    return e && e[3] ? n(e[3](input || {})) : '';
  }

  return { catalog: C, names: Object.keys(C), short, isPigeon, isLive, present, arg, SENDING_JOBS, SENDING_MODES };
});
