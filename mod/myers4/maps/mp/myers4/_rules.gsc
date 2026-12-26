// Pure rules: no builtins other than isdefined, no level or self state, no waits.

inList( list, value )
{
	for ( i = 0; i < list.size; i++ )
	{
		if ( list[i] == value )
			return true;
	}
	return false;
}

pair( first, second )
{
	result = [];
	result[0] = first;
	result[1] = second;
	return result;
}

damageAllowed( phase, attackerRole, victimRole, means )
{
	if ( phase != "HUNT" && phase != "LAST_HUMAN" )
		return false;

	if ( means == "MOD_MELEE" )
	{
		if ( attackerRole == "hunter" )
			return victimRole == "human";
		return attackerRole == "human" && victimRole == "hunter" && phase == "LAST_HUMAN";
	}

	if ( victimRole != "human" || ( attackerRole != "none" && attackerRole != "self" ) )
		return false;

	return means == "MOD_FALLING" || means == "MOD_TRIGGER_HURT" || means == "MOD_SUICIDE";
}

// An opposing hit may slow a living player, without forwarding any health
// damage to the engine. Lethal melee is handled separately by damageAllowed.
impactAllowed( phase, attackerRole, victimRole, means )
{
	if ( phase != "HUNT" && phase != "LAST_HUMAN" )
		return false;
	if ( !( attackerRole == "human" && victimRole == "hunter" ) &&
		!( attackerRole == "hunter" && victimRole == "human" ) )
		return false;
	if ( damageAllowed( phase, attackerRole, victimRole, means ) )
		return false;

	return means == "MOD_RIFLE_BULLET" || means == "MOD_PISTOL_BULLET" ||
		means == "MOD_HEAD_SHOT" || means == "MOD_GRENADE" ||
		means == "MOD_GRENADE_SPLASH" || means == "MOD_PROJECTILE" ||
		means == "MOD_PROJECTILE_SPLASH" || means == "MOD_EXPLOSIVE" ||
		means == "MOD_IMPACT" || means == "MOD_MELEE";
}

// hunterState is "alive", "knifed", "left" or "lost". Returns [outcome, reason].
evaluateRound( phase, humansAlive, hunterState, timeUp )
{
	if ( phase != "GRACE" && phase != "HUNT" && phase != "LAST_HUMAN" )
		return pair( "", "" );

	if ( hunterState == "left" )
		return pair( "aborted", "hunter_left" );
	if ( hunterState == "lost" )
		return pair( "aborted", "hunter_lost" );

	if ( hunterState == "knifed" )
	{
		if ( humansAlive == 0 )
			return pair( "draw", "both_eliminated" );
		return pair( "humans_win", "hunter_knifed" );
	}

	if ( humansAlive == 0 )
		return pair( "hunter_win", "humans_eliminated" );
	if ( timeUp )
		return pair( "humans_win", "time_expired" );

	return pair( "", "" );
}

// Index into names (join order). recent lists past hunters, oldest first.
pickHunter( names, recent )
{
	best = 0;
	bestLast = recent.size;
	for ( i = 0; i < names.size; i++ )
	{
		last = -1;
		for ( j = 0; j < recent.size; j++ )
		{
			if ( recent[j] == names[i] )
				last = j;
		}

		if ( last < bestLast )
		{
			best = i;
			bestLast = last;
		}
	}
	return best;
}

// The first pool map after current, in canonical order, that was not played recently.
fallbackMap( canon, pool, current, recent, fallback )
{
	start = 0;
	for ( i = 0; i < canon.size; i++ )
	{
		if ( canon[i] == current )
			start = i + 1;
	}

	for ( n = 0; n < canon.size; n++ )
	{
		i = start + n;
		if ( i >= canon.size )
			i = i - canon.size;

		if ( canon[i] != current && inList( pool, canon[i] ) && !inList( recent, canon[i] ) )
			return canon[i];
	}

	return fallback;
}
