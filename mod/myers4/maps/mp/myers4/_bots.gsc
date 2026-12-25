// Bot Warfare settings, adding and removing the solo hunter and unsticking it.

setDvars()
{
	cfg = level.m4.cfg;
	setdvar( "bots_main", 1 );
	setdvar( "bots_main_menu", 0 );
	setdvar( "bots_main_GUIDs", "" );
	setdvar( "bots_main_awareness_quality", cfg.bot_awareness );
	// Bot Warfare raises this at intermission, so it is reset on every level.
	setdvar( "bots_manage_add", 0 );
	setdvar( "bots_manage_fill", 0 );
	setdvar( "bots_manage_fill_kick", 0 );
	setdvar( "bots_team", "axis" );
	setdvar( "bots_team_force", 0 );
	setdvar( "bots_skill", cfg.bot_skill );
	setdvar( "bots_skill_min", cfg.bot_skill );
	setdvar( "bots_skill_max", cfg.bot_skill );
	setdvar( "bots_play_move", 1 );
	setdvar( "bots_play_knife", 1 );
	setdvar( "bots_play_fire", 0 );
	setdvar( "bots_play_nade", 0 );
	setdvar( "bots_play_ads", 0 );
	setdvar( "bots_play_killstreak", 0 );
	setdvar( "bots_play_target_other", 0 );
	setdvar( "bots_play_obj", 0 );
	setdvar( "bots_play_camp", 0 );
	setdvar( "bots_play_jumpdrop", 0 );
	setdvar( "bots_play_aim", 1 );
}

removeAll()
{
	bots = maps\mp\myers4\_players::bots();
	for ( i = 0; i < bots.size; i++ )
		kick( bots[i] getEntityNumber() );

	for ( i = 0; i < 20 && maps\mp\myers4\_players::bots().size; i++ )
		wait 0.25;
}

// Three tries of ten seconds. Gives up early when the number of humans changes.
addOne()
{
	for ( tries = 0; tries < 3; tries++ )
	{
		level maps\mp\bots\_bot::add_bot();
		until = getTime() + 10000;
		while ( getTime() < until )
		{
			if ( maps\mp\myers4\_players::bots().size )
				return true;
			if ( maps\mp\myers4\_players::eligible().size != 1 )
				return false;
			wait 0.25;
		}
	}
	return false;
}

watchStuck( bot )
{
	level notify( "m4_stuck_watch" );
	level endon( "m4_stuck_watch" );
	bot endon( "disconnect" );

	failures = 0;
	last = bot.origin;
	for ( ;; )
	{
		wait 12;

		if ( level.m4.phase != "HUNT" && level.m4.phase != "LAST_HUMAN" )
			return;

		moved = distance( bot.origin, last );
		last = bot.origin;
		if ( moved >= 64 || ( isDefined( bot.bot ) && isDefined( bot.bot.target ) ) )
		{
			failures = 0;
			continue;
		}

		bot notify( "kill_goal" );
		failures++;
		if ( failures >= 3 )
		{
			bot moveAway();
			last = bot.origin;
			failures = 0;
		}
	}
}

// Moves the bot to a spawn point at least 1000 units from every living human, or not at all.
moveAway()
{
	points = maps\mp\gametypes\_spawnlogic::getTeamSpawnPoints( "axis" );
	start = 0;
	if ( points.size )
		start = randomint( points.size );

	for ( n = 0; n < points.size; n++ )
	{
		point = points[( start + n ) % points.size];
		if ( !farFromHumans( point.origin ) )
			continue;

		self setOrigin( point.origin );
		self setPlayerAngles( point.angles );
		return;
	}
}

farFromHumans( origin )
{
	for ( i = 0; i < level.players.size; i++ )
	{
		player = level.players[i];
		if ( player.m4_role == "human" && player.m4_alive && distance( player.origin, origin ) < 1000 )
			return false;
	}
	return true;
}
