// Stand-in for stock _globallogic: only the behaviour the mod depends on. Not a copy.

init()
{
	level.onlineGame = getdvarint( "onlinegame" );
	level.rankedMatch = level.onlineGame && !getdvarint( "xblive_privatematch" );
	level.oldschool = getdvarint( "scr_oldschool" ) == 1;
	level.players = [];
}

SetupCallbacks()
{
	level.spawnPlayer = ::spawnPlayer;
	level.spawnClient = ::spawnClient;
	level.spawnSpectator = ::spawnSpectator;
	level.spawnIntermission = ::blank;
	level.onSpawnPlayer = ::blank;
	level.onXPEvent = ::blank;
	level.onDeadEvent = ::stockEndsMatch;
	level.onOneLeftEvent = ::stockEndsMatch;
	level.onTimeLimit = ::stockEndsMatch;
	level.onScoreLimit = ::stockEndsMatch;
	level.onForfeit = ::stockEndsMatch;
	level.autoassign = ::stockMenu;
	level.allies = ::stockMenu;
	level.axis = ::stockMenu;
	level.spectator = ::stockMenu;
	level.class = ::stockMenu;
}

blank( first, second )
{
}

stockMenu( response )
{
	self.stubStockMenu = true;
}

stockEndsMatch( team )
{
	setdvar( "stub_match_ended", 1 );
}

Callback_StartGameType()
{
	if ( !isDefined( game["state"] ) )
		game["state"] = "playing";
	game["menu_team"] = "team_marinesopfor";
	level.gameEnded = false;
	level.killcam = getdvar( "scr_game_allowkillcam" ) != "0";
	level.inPrematchPeriod = true;
	level thread prematch();
	setdvar( "g_TeamName_Allies", "Marines" );
	setdvar( "g_TeamName_Axis", "OpFor" );
}

prematch()
{
	wait 0.05;
	level.inPrematchPeriod = false;
}

Callback_PlayerConnect()
{
	self.statusicon = "hud_status_connecting";
	self waittill( "begin" );
	waittillframeend;
	level notify( "connected", self );
	level.players[level.players.size] = self;

	if ( game["state"] == "postgame" )
	{
		self.pers["team"] = "spectator";
		return;
	}

	level endon( "game_ended" );

	if ( !isDefined( self.pers["team"] ) )
	{
		self.pers["team"] = "spectator";
		self.stubOpenedMenu = true;
		[[level.spawnSpectator]]();
	}
	else if ( self.pers["team"] == "spectator" )
	{
		[[level.spawnSpectator]]();
		self.sessionteam = "spectator";
		self.sessionstate = "spectator";
	}
	else
	{
		self thread [[level.spawnClient]]();
	}
}

Callback_PlayerDisconnect()
{
	remaining = [];
	for ( i = 0; i < level.players.size; i++ )
	{
		if ( level.players[i] != self )
			remaining[remaining.size] = level.players[i];
	}
	level.players = remaining;
}

Callback_PlayerDamage( eInflictor, eAttacker, iDamage, iDFlags, sMeansOfDeath, sWeapon, vPoint, vDir, sHitLoc, psOffsetTime )
{
	if ( self.sessionteam == "spectator" || game["state"] == "postgame" )
		return;

	self finishPlayerDamage( eInflictor, eAttacker, iDamage, iDFlags, sMeansOfDeath, sWeapon, vPoint, vDir, sHitLoc, psOffsetTime );
}

Callback_PlayerKilled( eInflictor, attacker, iDamage, sMeansOfDeath, sWeapon, vDir, sHitLoc, psOffsetTime, deathAnimDuration )
{
	self endon( "spawned" );
	self notify( "killed_player" );

	if ( self.sessionteam == "spectator" || game["state"] == "postgame" )
		return;

	self.sessionstate = "dead";
	wait 2;
	self thread [[level.spawnClient]]();
}

Callback_PlayerLastStand( eInflictor, attacker, iDamage, sMeansOfDeath, sWeapon, vDir, sHitLoc, psOffsetTime, deathAnimDuration )
{
}

spawnPlayer()
{
	self endon( "disconnect" );
	self endon( "joined_spectators" );
	self notify( "spawned" );

	self.sessionteam = self.team;
	self.sessionstate = "playing";
	// Simulate stock spawn overwriting health, including Old School double.
	self.maxhealth = 100;
	if ( level.oldschool )
		self.maxhealth = 200;
	self.health = self.maxhealth;
	[[level.onSpawnPlayer]]();

	// Distinct fixture loadouts for Old School and the stock assault class.
	self takeAllWeapons();
	primary = "skorpion_mp";
	self setMoveSpeedScale( 1.0 );
	if ( !level.oldschool )
	{
		primary = "m16_mp";
		self setMoveSpeedScale( 0.95 );
	}
	self giveWeapon( primary );
	self setWeaponAmmoClip( primary, 20 );
	self setWeaponAmmoStock( primary, 40 );
	self giveWeapon( "frag_grenade_mp" );
	self setWeaponAmmoClip( "frag_grenade_mp", 2 );
	self freezeControls( false );

	waittillframeend;
	self notify( "spawned_player" );
}

spawnClient()
{
	self thread [[level.spawnPlayer]]();
}

spawnSpectator( origin, angles )
{
	self.sessionstate = "spectator";
}
