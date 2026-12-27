// Opt-in, read-only gameplay observations for reproducible tests. Never
// issues input, changes a player, or affects damage and round decisions.
// The separate alternating files retain the production status protocol.
start()
{
	self endon( "disconnect" );
	self endon( "death" );
	self endon( "joined_spectators" );
	self endon( "m4_weapons" );
	self.m4_obs_mantles = 0;
	self.m4_obs_impact = 0;
	self.m4_obs_denied = 0;
	self.m4_obs_forwarded = 0;
	self.m4_obs_last = "-|-|-|-|-|-";
	self.m4_obs_ready = true;

	mantling = false;
	while ( self.sessionstate == "playing" )
	{
		now = self isMantling();
		if ( now && !mantling )
			self.m4_obs_mantles++;
		mantling = now;
		wait 0.05;
	}
}

hit( attacker, means, amount, decision )
{
	if ( !isDefined( self.m4_obs_ready ) || !self.m4_obs_ready )
		return;

	if ( decision == "impact" )
		self.m4_obs_impact++;
	else if ( decision == "denied" )
		self.m4_obs_denied++;
	else
		self.m4_obs_forwarded++;

	entity = -1;
	if ( isDefined( attacker ) && isPlayer( attacker ) )
		entity = attacker getEntityNumber();

	// Game clock, decision, attacker entity, means, raw incoming damage,
	// and health immediately before the normal callback (if forwarded).
	self.m4_obs_last = getTime() + "|" + decision + "|" + entity + "|" + means +
		"|" + amount + "|" + self.health;
}

sample( seq )
{
	file = fs_fopen( "io/observe" + ( seq % 2 ) + ".txt", "write" );
	if ( file <= 0 )
		return;

	fs_writeline( file, "M4OBSERVE=1" );
	fs_writeline( file, "boot=" + getdvar( "m4_boot" ) );
	fs_writeline( file, "seq=" + seq );
	fs_writeline( file, "match=" + maps\mp\myers4\_host::matchId() );
	fs_writeline( file, "phase=" + level.m4.phase );
	fs_writeline( file, "tick=" + getTime() );

	for ( i = 0; i < level.players.size; i++ )
	{
		player = level.players[i];
		if ( !isDefined( player.m4_obs_ready ) || !player.m4_obs_ready || !isDefined( player.health ) )
			continue;

		weapon = "-";
		clip = 0;
		stock = 0;
		angle = ( 0, 0, 0 );
		weapons = 0;
		if ( player.sessionstate == "playing" )
		{
			angle = player getPlayerAngles();
			weapon = player getCurrentWeapon();
			list = player getWeaponsList();
			weapons = list.size;
			if ( isDefined( weapon ) && weapon != "none" && weapon != "" )
			{
				clip = player getWeaponAmmoClip( weapon );
				stock = player getWeaponAmmoStock( weapon );
			}
			else
				weapon = "-";
		}

		pos = player.origin;
		bot = 0;
		if ( player maps\mp\myers4\_players::isBot() )
			bot = 1;

		line = "p=" + player getEntityNumber() + "|" + player.m4_role + "|" + bot +
			"|" + player.sessionstate + "|" + player.health + "|" + player.maxhealth +
			"|" + int( pos[0] ) + "|" + int( pos[1] ) + "|" + int( pos[2] ) +
			"|" + int( angle[0] ) + "|" + int( angle[1] ) + "|" + int( angle[2] ) +
			"|" + weapon + "|" + clip + "|" + stock + "|" + weapons +
			"|" + player.m4_obs_mantles + "|" + player.m4_obs_impact +
			"|" + player.m4_obs_denied + "|" + player.m4_obs_forwarded +
			"|" + player.m4_obs_last + "|" + player.m4_slow_until + "|" + player.name;
		fs_writeline( file, line );
	}
	fs_writeline( file, "end=" + seq );
	fs_fclose( file );
}
