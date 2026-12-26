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
	self.m4_slow_until = 0;
	self.m4_speed_base = 1.0;
	if ( level.m4.cfg.observe_gameplay )
		self.m4_obs_ready = false;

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
	self clearImpact();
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

	// Old School may have already assigned double health in the stock spawn.
	// Enforce minuscule health for both roles after that initialisation.
	// The damage gate, not extra health, protects against disallowed attacks.
	self.maxhealth = 1;
	self.health = 1;

	// Player-controlled roles keep the stock class/Old School weapons,
	// ammunition and pickups. Retain knife-only AI (Bot Warfare fire off).
	self clearPerks();
	if ( self isBot() )
	{
		self takeAllWeapons();
		self giveWeapon( "beretta_mp" );
		self emptyWeapons();
		self switchToWeapon( "beretta_mp" );
	}
	self.m4_speed_base = self spawnSpeedScale();
	if ( level.m4.cfg.observe_gameplay )
		self thread maps\mp\myers4\_observe::start();

	// Let Bot Warfare reset its own spawn state before freezing.
	wait 0.05;
	nextPolicy = getTime();
	while ( self isActive() )
	{
		if ( self.m4_slow_until > 0 && getTime() >= self.m4_slow_until )
			self clearImpact();

		if ( getTime() >= nextPolicy )
		{
			if ( self isBot() )
				self emptyWeapons();
			if ( self.m4_role == "hunter" && level.m4.phase == "GRACE" )
				self setFrozen( true );
			nextPolicy = getTime() + 500;
		}
		wait 0.1;
	}
}

// Stock Old School and the knife-only bot use normal speed; the non-Old
// School stock assault class has rifle movement speed. The actual primary
// weapon class determines the baseline, so restoring after an impact does
// not accidentally grant a heavy loadout extra speed.
spawnSpeedScale()
{
	if ( level.oldschool || self isBot() )
		return 1.0;

	primaries = self getWeaponsListPrimaries();
	if ( primaries.size )
	{
		kind = weaponClass( primaries[0] );
		if ( kind == "rifle" )
			return 0.95;
		if ( kind == "mg" )
			return 0.875;
	}
	return 1.0;
}

applyImpact()
{
	// Each opposing non-lethal hit refreshes the same brief slow. Do not
	// multiply the previous scale or allow impacts to stack indefinitely.
	self.m4_slow_until = getTime() + 750;
	self setMoveSpeedScale( self.m4_speed_base * 0.7 );
}

clearImpact()
{
	if ( !isDefined( self.m4_slow_until ) || self.m4_slow_until <= 0 )
		return;
	self.m4_slow_until = 0;
	self setMoveSpeedScale( self.m4_speed_base );
}

emptyWeapons()
{
	// AI needs a held weapon for melee; only its pickups are kept empty.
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
	if ( frozen )
		self clearImpact();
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
	if ( !self isActive() || self.sessionstate != "playing" || iDamage <= 0 )
		return;

	attackerRole = roleOf( eAttacker, self );
	if ( !maps\mp\myers4\_rules::damageAllowed( level.m4.phase, attackerRole, self.m4_role, sMeansOfDeath ) )
	{
		if ( maps\mp\myers4\_rules::impactAllowed( level.m4.phase, attackerRole, self.m4_role, sMeansOfDeath )
			&& isDefined( eAttacker.m4_alive ) && eAttacker.m4_alive )
		{
			self applyImpact();
			if ( level.m4.cfg.observe_gameplay )
				self maps\mp\myers4\_observe::hit( eAttacker, sMeansOfDeath, iDamage, "impact" );
		}
		else if ( level.m4.cfg.observe_gameplay )
			self maps\mp\myers4\_observe::hit( eAttacker, sMeansOfDeath, iDamage, "denied" );
		return;
	}

	if ( level.m4.cfg.observe_gameplay )
		self maps\mp\myers4\_observe::hit( eAttacker, sMeansOfDeath, iDamage, "forwarded" );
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

	self clearImpact();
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
