// The round state machine. One thread owns it: IDLE, GRACE, HUNT, LAST_HUMAN, ENDING.

run()
{
	for ( ;; )
	{
		level.m4.phase = "IDLE";
		waitForHumans();
		if ( !gather() || !prepareOpponent() || !start() )
		{
			wait 0.25;
			continue;
		}

		finish( play() );
	}
}

waitForHumans()
{
	idle = false;
	for ( ;; )
	{
		if ( maps\mp\myers4\_players::eligible().size && !( isDefined( level.inPrematchPeriod ) && level.inPrematchPeriod ) )
			return;

		if ( !maps\mp\myers4\_players::eligible().size && maps\mp\myers4\_players::bots().size )
			maps\mp\myers4\_bots::removeAll();

		if ( !idle )
		{
			maps\mp\myers4\_hud::announce( "Waiting for players" );
			idle = true;
		}
		wait 0.25;
	}
}

// Waits for a group that is loading in together: 3 s of no new arrivals, 15 s at most.
gather()
{
	start = getTime();
	changed = start;
	count = 0;
	for ( ;; )
	{
		now = maps\mp\myers4\_players::eligible().size;
		if ( !now )
			return false;
		if ( now > count && count > 0 )
			changed = getTime();
		count = now;

		if ( getTime() - changed >= 3000 || getTime() - start >= 15000 )
			return true;
		wait 0.25;
	}
}

prepareOpponent()
{
	humans = maps\mp\myers4\_players::eligible().size;
	if ( !humans )
		return false;

	if ( humans >= 2 || maps\mp\myers4\_players::bots().size > 1 )
		maps\mp\myers4\_bots::removeAll();

	if ( humans >= 2 || maps\mp\myers4\_players::bots().size == 1 || maps\mp\myers4\_bots::addOne() )
	{
		maps\mp\myers4\_host::clearDetail( "bot_unavailable" );
		return true;
	}

	if ( maps\mp\myers4\_players::eligible().size != 1 )
		return false;

	maps\mp\myers4\_host::setDetail( "bot_unavailable" );
	maps\mp\myers4\_hud::announce( "Mike Myers is unavailable, retrying" );
	until = getTime() + 30000;
	while ( getTime() < until && maps\mp\myers4\_players::eligible().size == 1 )
		wait 0.25;
	return false;
}

start()
{
	humans = maps\mp\myers4\_players::eligible();
	bots = maps\mp\myers4\_players::bots();
	if ( !humans.size || ( humans.size == 1 && bots.size != 1 ) || ( humans.size > 1 && bots.size ) )
		return false;

	roster = [];
	names = [];
	for ( i = 0; i < humans.size && i < level.m4.cfg.max_humans; i++ )
	{
		roster[i] = humans[i];
		names[i] = humans[i].name;
	}

	if ( humans.size == 1 )
	{
		hunter = bots[0];
	}
	else
	{
		hunter = roster[maps\mp\myers4\_rules::pickHunter( names, maps\mp\myers4\_host::recentHunters() )];
		maps\mp\myers4\_host::addHunter( hunter.name );
	}

	level.m4.result = undefined;
	level.m4.restart = false;
	level.m4.botFailed = false;
	level.m4.hunter = hunter;
	level.m4.hunterState = "alive";
	level.m4.startTime = getTime();
	level.m4.graceEnd = getTime() + level.m4.cfg.grace_seconds * 1000;
	level.m4.endTime = getTime() + level.m4.cfg.round_seconds * 1000;
	level.m4.phase = "GRACE";
	maps\mp\myers4\_host::newMatch();

	for ( i = 0; i < roster.size; i++ )
	{
		if ( roster[i] != hunter )
			roster[i] maps\mp\myers4\_players::spawnAs( "human" );
	}
	hunter maps\mp\myers4\_players::spawnAs( "hunter" );

	setGameEndTime( level.m4.endTime );
	maps\mp\myers4\_hud::countdown( "Mike Myers is released in", level.m4.cfg.grace_seconds );
	counts = roster.size + "," + maps\mp\myers4\_players::bots().size;
	maps\mp\myers4\_host::addEvent( "round_start", getdvar( "mapname" ) + "," + counts );
	return true;
}

play()
{
	while ( !isDefined( level.m4.result ) )
	{
		wait 0.25;
		waittillframeend;
		advance();
		check();
	}
	return level.m4.result;
}

advance()
{
	if ( level.m4.phase == "GRACE" && getTime() >= level.m4.graceEnd )
	{
		level.m4.phase = "HUNT";
		maps\mp\myers4\_hud::announce( "" );
		if ( isDefined( level.m4.hunter ) && level.m4.hunter maps\mp\myers4\_players::isActive() )
		{
			level.m4.hunter maps\mp\myers4\_players::setFrozen( false );
			if ( level.m4.hunter maps\mp\myers4\_players::isBot() )
				level thread maps\mp\myers4\_bots::watchStuck( level.m4.hunter );
		}
	}

	if ( level.m4.phase == "HUNT" && maps\mp\myers4\_players::humansAlive() == 1 )
	{
		level.m4.phase = "LAST_HUMAN";
		maps\mp\myers4\_hud::announce( "Last Human: Mike Myers can now be knifed" );
	}
}

checkAtFrameEnd()
{
	// Lets every death of this frame register first, so two together are a draw.
	waittillframeend;
	check();
}

check()
{
	phase = level.m4.phase;
	if ( isDefined( level.m4.result ) || ( phase != "GRACE" && phase != "HUNT" && phase != "LAST_HUMAN" ) )
		return;

	result = undefined;
	if ( !maps\mp\myers4\_players::eligible().size )
		result = maps\mp\myers4\_rules::pair( "aborted", "no_humans" );
	else if ( level.m4.restart )
		result = maps\mp\myers4\_rules::pair( "aborted", "admin_restart" );
	else if ( level.m4.botFailed )
		result = maps\mp\myers4\_rules::pair( "aborted", "bot_failed" );
	else
	{
		alive = maps\mp\myers4\_players::humansAlive();
		timeUp = getTime() >= level.m4.endTime;
		ruled = maps\mp\myers4\_rules::evaluateRound( phase, alive, level.m4.hunterState, timeUp );
		if ( ruled[0] != "" )
			result = ruled;
	}

	if ( isDefined( result ) )
	{
		level.m4.result = result;
		level.m4.phase = "ENDING";
	}
}

// Called before the player is removed from level.players.
playerLeft( player )
{
	wasHunter = player.m4_role == "hunter" && player.m4_alive;
	player.m4_alive = false;
	player.m4_ready = false;

	if ( wasHunter && player maps\mp\myers4\_players::isBot() )
		level.m4.botFailed = true;
	else if ( wasHunter )
		level.m4.hunterState = "left";

	level thread checkAtFrameEnd();
}

requestRestart()
{
	phase = level.m4.phase;
	if ( phase != "GRACE" && phase != "HUNT" && phase != "LAST_HUMAN" )
		return false;

	level.m4.restart = true;
	return true;
}

outcomeText( outcome )
{
	if ( outcome == "humans_win" )
		return "Humans win";
	if ( outcome == "hunter_win" )
		return "Mike Myers wins";
	if ( outcome == "draw" )
		return "Draw";
	return "Round restarted";
}

finish( result )
{
	outcome = result[0];
	duration = int( ( getTime() - level.m4.startTime ) / 1000 );
	setGameEndTime( 0 );
	maps\mp\myers4\_host::addEvent( "round_end", outcome + "," + result[1] + "," + duration );

	// Nobody to show anything to: tidy up and stay on this map.
	if ( result[1] == "no_humans" )
	{
		level.m4.phase = "IDLE";
		for ( i = 0; i < level.players.size; i++ )
		{
			level.players[i].m4_role = "spectator";
			level.players[i].m4_alive = false;
		}
		maps\mp\myers4\_host::dropVote();
		maps\mp\myers4\_bots::removeAll();
		return;
	}

	// The stock endGame() would return to the lobby and write stats, so end the round ourselves.
	game["state"] = "postgame";
	level.gameEnded = true;
	level.gameEndTime = getTime();
	level notify( "game_ended" );
	for ( i = 0; i < level.players.size; i++ )
		level.players[i] maps\mp\myers4\_players::setFrozen( true );

	maps\mp\myers4\_hud::announce( outcomeText( outcome ) );
	wait level.m4.cfg.intermission_seconds;
	maps\mp\myers4\_bots::removeAll();

	// Stock restart clears postgame state before handing off to the engine.
	// Do the same for a full map load; game state may outlive the level.
	game["state"] = "playing";

	engineRotation = false;
	if ( outcome == "aborted" || level.m4.cfg.map_rotation == "restart" )
	{
		if ( level.m4.cfg.map_rotation == "restart" )
			maps\mp\myers4\_host::dropVote();
		maps\mp\myers4\_host::beginChange( getdvar( "mapname" ) );
		println( "Myers4: restarting current map " + getdvar( "mapname" ) );
		map_restart( true );
	}
	else
	{
		next = maps\mp\myers4\_host::nextMap();
		maps\mp\myers4\_host::beginChange( next );
		println( "Myers4: changing map from " + getdvar( "mapname" ) + " to " + next );
		// A physical private match has been observed to disconnect on the
		// raw map command. Try the native server rotation handoff instead.
		// "engine" also allows an offline guest to exercise this same path.
		engineRotation = level.m4.cfg.map_rotation == "engine" ||
			( getdvarint( "onlinegame" ) == 1 && getdvarint( "xblive_privatematch" ) == 1 );
		if ( engineRotation )
		{
			maps\mp\myers4\_host::prepareEngineRotation( next );
			println( "Myers4: native map_rotate requested for " + next );
			exec( "map_rotate" );
		}
		else
			exec( "map " + next );
	}

	// A successful change unloads this thread long before the wait ends.
	wait 20;
	maps\mp\myers4\_host::changeFailed();
	game["state"] = "playing";
	if ( engineRotation )
		map_restart( true );
	else
		map_restart( false );
	level waittill( "m4_never" );
}
