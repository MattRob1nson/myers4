// Myers4: initialisation, connect and disconnect handling and the menu gates.

setup()
{
	level.m4 = spawnstruct();
	level.m4.cfg = maps\mp\myers4\_config::load();
	level.m4.phase = "IDLE";

	// Allow offline matches and explicitly enabled, positively identified private matches.
	level.m4.blocked = !matchAllowed();
	if ( level.m4.blocked )
	{
		println( "Myers4: match is not eligible (offline or opted-in unranked private only)" );
		return;
	}

	level.callbackPlayerConnect = ::onPlayerConnect;
	level.callbackPlayerDisconnect = ::onPlayerDisconnect;
	level.callbackPlayerDamage = maps\mp\myers4\_players::onDamage;
	level.callbackPlayerKilled = maps\mp\myers4\_players::onKilled;

	setRuleDvars();
	setOldschool();
	maps\mp\myers4\_bots::setDvars();
}

// Check only engine-provided session state; never write online/private/ranked flags.
matchAllowed()
{
	if ( isDefined( level.rankedMatch ) && level.rankedMatch )
		return false;

	online = getdvarint( "onlinegame" );
	if ( online == 0 )
		return true;

	// Missing ranked state or a non-private session must fail closed.
	return online == 1 && level.m4.cfg.allow_private_lobbies && isDefined( level.rankedMatch )
		&& !level.rankedMatch && getdvarint( "xblive_privatematch" ) == 1;
}

setRuleDvars()
{
	setdvar( "scr_war_scorelimit", 0 );
	setdvar( "scr_war_timelimit", 0 );
	setdvar( "scr_war_roundlimit", 1 );
	setdvar( "scr_war_numlives", 0 );
	setdvar( "scr_game_allowkillcam", 0 );
	setdvar( "scr_game_hardpoints", 0 );
	setdvar( "scr_teambalance", 0 );
	setdvar( "scr_team_fftype", 0 );
	setdvar( "scr_player_maxhealth", 1 );
}

setOldschool()
{
	if ( !level.m4.cfg.oldschool || ( isDefined( level.oldschool ) && level.oldschool ) )
		return;

	// _globallogic::init() has already run, so repeat what it does for old school.
	setdvar( "scr_oldschool", 1 );
	level.oldschool = true;
	setdvar( "jump_height", 64 );
	setdvar( "jump_slowdownEnable", 0 );
	setdvar( "bg_fallDamageMinHeight", 256 );
	setdvar( "bg_fallDamageMaxHeight", 512 );
	setdvar( "player_sprintUnlimited", 1 );
	setdvar( "player_clipSizeMultiplier", 2.0 );
}

beforeStartGameType()
{
	if ( level.m4.blocked )
		return;

	level.timeLimitOverride = true;
	level.onDeadEvent = ::ignoreEvent;
	level.onOneLeftEvent = ::ignoreEvent;
	level.onTimeLimit = ::ignoreEvent;
	level.onScoreLimit = ::ignoreEvent;
	level.onForfeit = ::ignoreEvent;
	level.onXPEvent = ::ignoreEvent;
	level.autoassign = ::menuGate;
	level.allies = ::menuGate;
	level.axis = ::menuGate;
	level.spectator = ::menuGate;
	level.class = ::menuGate;
	level.spawnClient = maps\mp\myers4\_players::spawnGate;
}

afterStartGameType()
{
	maps\mp\myers4\_host::init();
	if ( level.m4.blocked )
		return;

	level.killcam = false;
	maps\mp\myers4\_hud::init();
	level thread scripts\mp\bots_adapter_cod4x::init();
	level thread scripts\mp\bots::init();
	level thread setTeamNames();
	level thread maps\mp\myers4\_round::run();
}

setTeamNames()
{
	// Set after the stock team scripts. Whether the stock scoreboard shows these is UNVERIFIED.
	wait 0.05;
	setdvar( "g_TeamName_Allies", "Humans" );
	setdvar( "g_TeamName_Axis", "Mike Myers" );
}

ignoreEvent( first, second, third )
{
}

onPlayerConnect()
{
	self.m4_role = "spectator";
	self.m4_alive = false;
	self.m4_ready = false;
	// Stops the stock script opening a team menu or spawning the player.
	self.pers["team"] = "spectator";
	self thread onBegin();
	self maps\mp\gametypes\_globallogic::Callback_PlayerConnect();
}

onBegin()
{
	self endon( "disconnect" );
	self waittill( "begin" );
	// The stock callback adds us to level.players at the end of this frame.
	wait 0.05;
	self.m4_ready = true;

	if ( self maps\mp\myers4\_players::isBot() )
		return;

	if ( level.m4.cfg.brand_client_dvars )
		self setClientDvars( "g_TeamName_Allies", "Humans", "g_TeamName_Axis", "Mike Myers" );
	self maps\mp\myers4\_hud::addPlayer();

	if ( self maps\mp\myers4\_players::isHost() )
		return;

	if ( !isDefined( self.pers["m4_joined"] ) )
	{
		self.pers["m4_joined"] = true;
		maps\mp\myers4\_host::addEvent( "player_join", self.name );
	}
}

onPlayerDisconnect()
{
	name = self.name;
	report = !self maps\mp\myers4\_players::isBot() && !self maps\mp\myers4\_players::isHost();
	maps\mp\myers4\_round::playerLeft( self );
	self maps\mp\gametypes\_globallogic::Callback_PlayerDisconnect();
	if ( report )
		maps\mp\myers4\_host::addEvent( "player_leave", name );
}

menuGate( response )
{
	self closeMenu();
	self closeInGameMenu();

	if ( self maps\mp\myers4\_players::isBot() || self maps\mp\myers4\_players::isActive() )
		return;

	if ( self maps\mp\myers4\_players::isHost() )
		self iprintln( "The host only spectates" );
	else
		self iprintln( "You will join the next round" );
}
