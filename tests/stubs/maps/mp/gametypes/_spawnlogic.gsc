// Stand-in: two team spawn points, one near the map origin and one far from it.

getTeamSpawnPoints( team )
{
	points = [];
	points[0] = point( ( 0, 0, 0 ) );
	points[1] = point( ( 5000, 0, 0 ) );
	return points;
}

point( origin )
{
	result = spawnstruct();
	result.origin = origin;
	result.angles = ( 0, 0, 0 );
	return result;
}
