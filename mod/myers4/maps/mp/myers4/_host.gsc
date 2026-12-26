// Files shared with the agent (docs/protocol.md section 2) and the state that must
// survive a map change, kept in non-archived m4_ dvars.

init()
{
	if ( getdvar( "m4_boot" ) == "" )
	{
		setdvar( "m4_boot", "b" + ( randomint( 900000000 ) + 100000000 ) );
		addEvent( "host_ready", "-" );
	}

	if ( level.m4.blocked )
	{
		restoreEngineRotation();
		setdvar( "m4_detail", "online_blocked" );
		level thread statusLoop();
		return;
	}

	clearDetail( "online_blocked" );
	mapLoaded();
	level thread statusLoop();
	level thread commandLoop();
}

statusLoop()
{
	for ( ;; )
	{
		writeStatus();
		wait level.m4.cfg.status_interval;
	}
}

matchId()
{
	id = getdvar( "m4_match" );
	if ( id == "" )
		return "-";
	return id;
}

newMatch()
{
	n = getdvarint( "m4_matchnum" ) + 1;
	setdvar( "m4_matchnum", n );
	setdvar( "m4_match", getdvar( "m4_boot" ) + "-" + n );
	clearDetail( "map_change_failed" );
}

setDetail( detail )
{
	setdvar( "m4_detail", detail );
	writeStatus();
}

clearDetail( detail )
{
	if ( getdvar( "m4_detail" ) == detail )
		setdvar( "m4_detail", "" );
}

addEvent( type, payload )
{
	n = getdvarint( "m4_evnum" ) + 1;
	setdvar( "m4_evnum", n );
	setdvar( "m4_ev" + ( n % 8 ), n + "|" + type + "|" + matchId() + "|" + payload );
	writeStatus();
}

// A later result for the same command replaces the earlier one.
addAck( id, state, reason )
{
	line = id + "|" + state + "|" + reason + "|" + matchId();
	n = getdvarint( "m4_acknum" );
	for ( i = 0; i < 4; i++ )
	{
		old = strtok( getdvar( "m4_ack" + i ), "|" );
		if ( old.size && old[0] == id )
		{
			setdvar( "m4_ack" + i, line );
			writeStatus();
			return;
		}
	}

	setdvar( "m4_ack" + ( n % 4 ), line );
	setdvar( "m4_acknum", n + 1 );
	writeStatus();
}

writeStatus()
{
	seq = getdvarint( "m4_seq" ) + 1;
	setdvar( "m4_seq", seq );

	file = fs_fopen( "io/status" + ( seq % 2 ) + ".txt", "write" );
	if ( file <= 0 )
		return;

	phase = level.m4.phase;
	left = 0;
	if ( phase == "GRACE" || phase == "HUNT" || phase == "LAST_HUMAN" )
	{
		left = int( ( level.m4.endTime - getTime() + 999 ) / 1000 );
		if ( left < 0 )
			left = 0;
	}

	lines = [];
	humans = 0;
	bots = 0;
	if ( !level.m4.blocked && isDefined( level.players ) )
	{
		for ( i = 0; i < level.players.size; i++ )
		{
			player = level.players[i];
			if ( !isDefined( player.m4_ready ) || !player.m4_ready || player maps\mp\myers4\_players::isHost() )
				continue;

			botFlag = 0;
			if ( player maps\mp\myers4\_players::isBot() )
			{
				botFlag = 1;
				bots++;
			}
			else
				humans++;

			alive = 0;
			if ( player.m4_alive )
				alive = 1;
			lines[lines.size] = "p=" + player.m4_role + "|" + alive + "|" + botFlag + "|" + player.name;
		}
	}

	health = "ok";
	detail = getdvar( "m4_detail" );
	if ( detail == "" )
		detail = "-";
	else if ( detail == "online_blocked" )
		health = "paused";
	else
		health = "degraded";

	next = getdvar( "m4_next" );
	if ( next == "" )
		next = "-";

	fs_writeline( file, "M4STATUS=1" );
	fs_writeline( file, "boot=" + getdvar( "m4_boot" ) );
	fs_writeline( file, "seq=" + seq );
	fs_writeline( file, "match=" + matchId() );
	fs_writeline( file, "phase=" + phase );
	fs_writeline( file, "map=" + getdvar( "mapname" ) );
	fs_writeline( file, "mode=myers4" );
	fs_writeline( file, "left=" + left );
	fs_writeline( file, "humans=" + humans );
	fs_writeline( file, "bots=" + bots );
	fs_writeline( file, "next=" + next );
	fs_writeline( file, "health=" + health );
	fs_writeline( file, "detail=" + detail );

	for ( i = 0; i < lines.size; i++ )
		fs_writeline( file, lines[i] );

	evnum = getdvarint( "m4_evnum" );
	for ( n = evnum - 7; n <= evnum; n++ )
	{
		if ( n > 0 )
			fs_writeline( file, "ev=" + getdvar( "m4_ev" + ( n % 8 ) ) );
	}

	acknum = getdvarint( "m4_acknum" );
	for ( n = acknum - 4; n < acknum; n++ )
	{
		if ( n >= 0 )
			fs_writeline( file, "ack=" + getdvar( "m4_ack" + ( n % 4 ) ) );
	}

	fs_writeline( file, "end=" + seq );
	fs_fclose( file );
}

commandLoop()
{
	for ( ;; )
	{
		pollCommand();
		wait 1;
	}
}

answered( id )
{
	for ( i = 0; i < 8; i++ )
	{
		if ( getdvar( "m4_seen" + i ) == id )
			return true;
	}
	return false;
}

remember( id )
{
	n = getdvarint( "m4_seennum" );
	setdvar( "m4_seen" + ( n % 8 ), id );
	setdvar( "m4_seennum", n + 1 );
}

// True when the first line is M4CMD=1 and the last one is end=<id>.
complete( id )
{
	file = fs_fopen( "io/cmd.txt", "read" );
	if ( file <= 0 )
		return false;

	first = fs_readline( file );
	last = "";
	for ( i = 0; i < 16; i++ )
	{
		line = fs_readline( file );
		if ( !isDefined( line ) )
			break;
		if ( line != "" )
			last = line;
	}
	fs_fclose( file );

	return isDefined( first ) && first == "M4CMD=1" && last == "end=" + id;
}

pollCommand()
{
	values = maps\mp\myers4\_config::readPairs( "io/cmd.txt" );
	id = values["id"];
	if ( !isDefined( id ) || id == "none" || answered( id ) || !complete( id ) )
		return;

	remember( id );
	type = values["type"];
	if ( !isDefined( type ) )
		type = "";

	if ( !isDefined( values["boot"] ) || values["boot"] != getdvar( "m4_boot" ) )
		addAck( id, "rejected", "stale_boot" );
	else if ( !isDefined( values["match"] ) || values["match"] != matchId() )
		addAck( id, "rejected", "stale_match" );
	else if ( type == "set_next_map" )
		setNextMap( id, values["map"] );
	else if ( type == "restart_round" )
	{
		if ( maps\mp\myers4\_round::requestRestart() )
			addAck( id, "applied", "-" );
		else
			addAck( id, "rejected", "not_running" );
	}
	else
		addAck( id, "rejected", "bad_type" );
}

setNextMap( id, map )
{
	if ( level.m4.cfg.map_rotation == "restart" )
	{
		addAck( id, "rejected", "rotation_disabled" );
		return;
	}

	if ( !isDefined( map ) || !maps\mp\myers4\_rules::inList( level.m4.cfg.maps, map ) )
	{
		addAck( id, "rejected", "bad_map" );
		return;
	}

	if ( getdvar( "m4_target" ) != "" )
	{
		addAck( id, "rejected", "too_late" );
		return;
	}

	old = getdvar( "m4_pending" );
	if ( old != "" )
		addAck( old, "rejected", "superseded" );

	setdvar( "m4_pending", id );
	setdvar( "m4_next", map );
	setdvar( "m4_pendmatch", matchId() );
	addAck( id, "accepted", "-" );
}

clearVote()
{
	setdvar( "m4_pending", "" );
	setdvar( "m4_next", "" );
	setdvar( "m4_pendmatch", "" );
}

dropVote()
{
	id = getdvar( "m4_pending" );
	if ( id == "" )
		return;

	clearVote();
	addAck( id, "rejected", "map_change_failed" );
}

history()
{
	list = strtok( getdvar( "m4_history" ), "," );
	current = getdvar( "mapname" );
	if ( !list.size || list[list.size - 1] != current )
		list[list.size] = current;
	return list;
}

nextMap()
{
	if ( getdvar( "m4_pending" ) != "" && getdvar( "m4_pendmatch" ) == matchId() )
		return getdvar( "m4_next" );

	canon = maps\mp\myers4\_config::allMaps();
	return maps\mp\myers4\_rules::fallbackMap( canon, level.m4.cfg.maps, getdvar( "mapname" ), history(), "mp_crash" );
}

beginChange( target )
{
	// Only the last three maps count as recent.
	list = history();
	start = list.size - 3;
	if ( start < 0 )
		start = 0;
	text = list[start];
	for ( i = start + 1; i < list.size; i++ )
		text = text + "," + list[i];
	setdvar( "m4_history", text );

	setdvar( "m4_prevmap", getdvar( "mapname" ) );
	setdvar( "m4_target", target );
	writeStatus();
}

// Save only the two stock rotation dvars. Never change private/online/ranked
// session flags, and restore the user's rotation after the engine handoff.
prepareEngineRotation( target )
{
	setdvar( "m4_saved_rotation", getdvar( "sv_mapRotation" ) );
	setdvar( "m4_saved_rotation_current", getdvar( "sv_mapRotationCurrent" ) );
	setdvar( "m4_engine_rotation_pending", 1 );
	setdvar( "sv_mapRotation", "map " + target );
	setdvar( "sv_mapRotationCurrent", "map " + target );
}

restoreEngineRotation()
{
	if ( getdvarint( "m4_engine_rotation_pending" ) != 1 )
		return;

	setdvar( "sv_mapRotation", getdvar( "m4_saved_rotation" ) );
	setdvar( "sv_mapRotationCurrent", getdvar( "m4_saved_rotation_current" ) );
	setdvar( "m4_saved_rotation", "" );
	setdvar( "m4_saved_rotation_current", "" );
	setdvar( "m4_engine_rotation_pending", 0 );
}

mapLoaded()
{
	restoreEngineRotation();
	target = getdvar( "m4_target" );
	if ( target == "" )
		return;

	setdvar( "m4_target", "" );
	current = getdvar( "mapname" );
	id = getdvar( "m4_pending" );
	wanted = getdvar( "m4_next" );
	clearVote();

	clearDetail( "map_change_failed" );
	addEvent( "map_loaded", current );
	if ( id == "" )
		return;

	if ( wanted == current )
		addAck( id, "applied", "-" );
	else
		addAck( id, "rejected", "map_change_failed" );
}

changeFailed()
{
	restoreEngineRotation();
	setdvar( "m4_target", "" );
	setdvar( "m4_detail", "map_change_failed" );
	dropVote();
	addEvent( "error", "map_change_failed" );
}

recentHunters()
{
	result = [];
	n = getdvarint( "m4_huntnum" );
	for ( i = n - 16; i < n; i++ )
	{
		if ( i >= 0 )
			result[result.size] = getdvar( "m4_hunt" + ( i % 16 ) );
	}
	return result;
}

addHunter( name )
{
	n = getdvarint( "m4_huntnum" );
	setdvar( "m4_hunt" + ( n % 16 ), name );
	setdvar( "m4_huntnum", n + 1 );
}
