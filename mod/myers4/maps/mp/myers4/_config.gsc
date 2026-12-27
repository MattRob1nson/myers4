// Reads config/myers4.cfg (key=value). Every key has a default and numbers are clamped.

load()
{
	values = readPairs( "config/myers4.cfg" );
	cfg = spawnstruct();
	cfg.round_seconds = number( values["round_seconds"], 900, 30, 3600 );
	cfg.grace_seconds = number( values["grace_seconds"], 30, 0, 120 );
	cfg.intermission_seconds = number( values["intermission_seconds"], 10, 0, 10 );
	cfg.max_humans = number( values["max_humans"], 12, 1, 18 );
	cfg.bot_skill = number( values["bot_skill"], 3, 1, 7 );
	cfg.bot_awareness = number( values["bot_awareness"], 2, 0, 4 );
	cfg.oldschool = number( values["oldschool"], 1, 0, 1 );
	cfg.brand_client_dvars = number( values["brand_client_dvars"], 1, 0, 1 );
	cfg.status_interval = number( values["status_interval"], 2, 1, 10 );
	cfg.hud = number( values["hud"], 1, 0, 1 );
	// Optional diagnostic observation only. Never controls gameplay.
	cfg.observe_gameplay = number( values["observe_gameplay"], 0, 0, 1 );
	// Only an explicit 1 opts in to experimental private-match support.
	cfg.allow_private_lobbies = isDefined( values["allow_private_lobbies"] ) && values["allow_private_lobbies"] == "1";

	// There is no validated survivor AI, so a lone human can only be a survivor.
	if ( isDefined( values["solo_role"] ) && values["solo_role"] != "survivor" )
		println( "Myers4: only solo_role=survivor is supported" );
	cfg.solo_role = "survivor";

	// Optional fallback for consoles which cannot complete a full map transition.
	cfg.map_rotation = "rotate";
	if ( isDefined( values["map_rotation"] ) && values["map_rotation"] == "restart" )
		cfg.map_rotation = "restart";
	cfg.maps = pool( values["maps"] );
	return cfg;
}

// Also used for cmd.txt. Returns an empty array when the file cannot be opened.
readPairs( path )
{
	values = [];
	file = fs_fopen( path, "read" );
	if ( file <= 0 )
		return values;

	for ( i = 0; i < 64; i++ )
	{
		line = fs_readline( file );
		if ( !isDefined( line ) )
			break;

		parts = strtok( line, "=" );
		if ( parts.size < 2 )
			continue;

		key = firstWord( parts[0] );
		value = firstWord( parts[1] );
		if ( key != "" && value != "" )
			values[key] = value;
	}

	fs_fclose( file );
	return values;
}

firstWord( text )
{
	words = strtok( text, " " );
	if ( !words.size )
		return "";
	return words[0];
}

isNumber( text )
{
	for ( i = 0; i < text.size; i++ )
	{
		if ( !isSubStr( "0123456789", getSubStr( text, i, i + 1 ) ) )
			return false;
	}
	return text.size > 0 && text.size < 7;
}

number( text, fallback, low, high )
{
	if ( !isDefined( text ) || !isNumber( text ) )
		return fallback;

	value = int( text );
	if ( value < low )
		return low;
	if ( value > high )
		return high;
	return value;
}

// The maps in shared/maps.json, in the same order.
allMaps()
{
	list = "mp_crash,mp_crossfire,mp_backlot,mp_strike,mp_overgrown,mp_citystreets,mp_vacant";
	list = list + ",mp_pipeline,mp_bloc,mp_convoy,mp_bog,mp_farm,mp_showdown,mp_countdown";
	list = list + ",mp_cargoship,mp_shipment";
	return strtok( list, "," );
}

pool( text )
{
	all = allMaps();
	if ( !isDefined( text ) )
		return all;

	wanted = strtok( text, "," );
	result = [];
	for ( i = 0; i < all.size; i++ )
	{
		if ( maps\mp\myers4\_rules::inList( wanted, all[i] ) )
			result[result.size] = all[i];
	}

	if ( !result.size )
		return all;
	return result;
}
