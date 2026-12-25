// Who is who, spawning, the weapon policy and the damage and kill wrappers.

isBot()
{
	// Engine-backed CoD Xe field. Bot Warfare clears pers["isBot"] while bots are alive.
	return isDefined( self.isbot ) && self.isbot;
}

isHost()
{
	return self getEntityNumber() == 0 && !self isBot();
}

isActive()
{
	return self.m4_alive && ( self.m4_role == "human" || self.m4_role == "hunter" );
}

// Connected people who may play, in join order.
eligible()
{
	result = [];
	for ( i = 0; i < level.players.size; i++ )
	{
		player = level.players[i];
		if ( isDefined( player.m4_ready ) && player.m4_ready && !player isBot() && !player isHost() )
			result[result.size] = player;
	}
	return result;
}

bots()
{
	result = [];
	for ( i = 0; i < level.players.size; i++ )
	{
		player = level.players[i];
		if ( isDefined( player.m4_ready ) && player.m4_ready && player isBot() )
			result[result.size] = player;
	}
	return result;
}

humansAlive()
{
	count = 0;
	for ( i = 0; i < level.players.size; i++ )
	{
		player = level.players[i];
		if ( isDefined( player.m4_role ) && player.m4_role == "human" && player.m4_alive )
			count++;
	}
	return count;
}

spawnAs( role )
{
	self.m4_role = role;
	self.m4_alive = true;

	team = "allies";
	if ( role == "hunter" )
		team = "axis";

	self closeMenu();
	self closeInGameMenu();
	self.pers["team"] = team;
	self.team = team;
	self.sessionteam = team;
	self.pers["class"] = undefined;
	if ( !level.oldschool )
		self.pers["class"] = "CLASS_ASSAULT";
	self.class = self.pers["class"];

	self thread weaponPolicy();
	self thread [[level.spawnPlayer]]();
	self maps\mp\myers4\_hud::showRole();
}

makeSpectator()
{
	self.pers["team"] = "spectator";
	self.team = "spectator";
	self.sessionteam = "spectator";
	self.pers["class"] = undefined;
	self.class = undefined;
	[[level.spawnSpectator]]();
	self notify( "joined_spectators" );
}

// Replaces level.spawnClient: the stock script never respawns anyone.
spawnGate( timeAlreadyPassed )
{
	if ( self isActive() )
		return;

	self makeSpectator();
}

weaponPolicy()
{
	self endon( "disconnect" );
	self endon( "death" );
	self endon( "joined_spectators" );
	self notify( "m4_weapons" );
	self endon( "m4_weapons" );

	self waittill( "spawned_player" );

	self takeAllWeapons();
	self clearPerks();
	self giveWeapon( "beretta_mp" );
	self emptyWeapons();
	self switchToWeapon( "beretta_mp" );
	// Let Bot Warfare reset its own spawn state before freezing.
	wait 0.05;

	while ( self isActive() )
	{
		self emptyWeapons();
		if ( self.m4_role == "hunter" && level.m4.phase == "GRACE" )
			self setFrozen( true );
		wait 0.5;
	}
}

emptyWeapons()
{
	// The knife needs a held weapon; old school pickups stay in the world but get no ammo.
	list = self getWeaponsList();
	if ( !list.size )
	{
		self giveWeapon( "beretta_mp" );
		list = self getWeaponsList();
	}

	for ( i = 0; i < list.size; i++ )
	{
		self setWeaponAmmoClip( list[i], 0 );
		self setWeaponAmmoStock( list[i], 0 );
	}
}

setFrozen( frozen )
{
	self freezeControls( frozen );
	if ( self isBot() && isDefined( self.bot ) )
		self maps\mp\bots\_bot_utility::BotFreezeControls( frozen );
}

roleOf( attacker, victim )
{
	if ( !isDefined( attacker ) || !isPlayer( attacker ) )
		return "none";
	if ( attacker == victim )
		return "self";
	if ( !isDefined( attacker.m4_role ) )
		return "spectator";
	return attacker.m4_role;
}

onDamage( eInflictor, eAttacker, iDamage, iDFlags, sMeansOfDeath, sWeapon, vPoint, vDir, sHitLoc, psOffsetTime )
{
	attackerRole = roleOf( eAttacker, self );
	if ( !maps\mp\myers4\_rules::damageAllowed( level.m4.phase, attackerRole, self.m4_role, sMeansOfDeath ) )
		return;

	self maps\mp\gametypes\_globallogic::Callback_PlayerDamage( eInflictor, eAttacker, iDamage, iDFlags, sMeansOfDeath, sWeapon, vPoint, vDir, sHitLoc, psOffsetTime );
}

onKilled( eInflictor, attacker, iDamage, sMeansOfDeath, sWeapon, vDir, sHitLoc, psOffsetTime, deathAnimDuration )
{
	// Recorded before the stock callback, which waits before it returns.
	self recordDeath( attacker, sMeansOfDeath );
	self maps\mp\gametypes\_globallogic::Callback_PlayerKilled( eInflictor, attacker, iDamage, sMeansOfDeath, sWeapon, vDir, sHitLoc, psOffsetTime, deathAnimDuration );
}

recordDeath( attacker, means )
{
	if ( !self isActive() )
		return;

	self.m4_alive = false;
	if ( self.m4_role == "hunter" )
	{
		level.m4.hunterState = "lost";
		if ( means == "MOD_MELEE" && level.m4.phase == "LAST_HUMAN" && roleOf( attacker, self ) == "human" )
			level.m4.hunterState = "knifed";
	}
	else
	{
		self.m4_role = "eliminated";
		self maps\mp\myers4\_hud::showRole();
	}

	level thread maps\mp\myers4\_round::checkAtFrameEnd();
}
