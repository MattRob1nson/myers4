// Stand-in for Bot Warfare's _bot: add_bot, per-bot state and its callback hook.

init()
{
	level thread hookCallbacks();
	level thread onConnected();
}

hookCallbacks()
{
	wait 0.05;
	level.prevcallbackplayerdamage = level.callbackPlayerDamage;
	level.callbackPlayerDamage = ::onPlayerDamage;
}

onPlayerDamage( eInflictor, eAttacker, iDamage, iDFlags, sMeansOfDeath, sWeapon, vPoint, vDir, sHitLoc, timeOffset )
{
	self [[level.prevcallbackplayerdamage]]( eInflictor, eAttacker, iDamage, iDFlags, sMeansOfDeath, sWeapon, vPoint, vDir, sHitLoc, timeOffset );
}

onConnected()
{
	for ( ;; )
	{
		level waittill( "connected", player );
		if ( player.isbot )
			player thread watchSpawns();
	}
}

watchSpawns()
{
	self endon( "disconnect" );
	self.bot = spawnstruct();
	for ( ;; )
	{
		self.bot.isfrozen = false;
		self waittill( "spawned_player" );
		self.bot.isfrozen = false;
	}
}

add_bot()
{
	bot = addtestclient( "[BOT] Mike Myers" );
	if ( isDefined( bot ) )
		bot.pers["isBot"] = true;
}
