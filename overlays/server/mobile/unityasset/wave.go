package unityasset

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"os"

	"github.com/jfreymuth/oggvorbis"
)

// Browsers without a Vorbis decoder can play the same audio as 16-bit PCM.
// Keep a single block of samples in memory, including for long music tracks.
func writeWave(file io.WriteSeeker, ogg []byte) (err error) {
	defer func() {
		if recover() != nil {
			err = errors.New("invalid Vorbis stream")
		}
	}()
	stream, err := oggvorbis.NewReader(bytes.NewReader(ogg))
	if err != nil {
		return err
	}
	rate, channels := stream.SampleRate(), stream.Channels()
	if channels < 1 || channels > 2 || rate <= 0 || rate > 192000 {
		return fmt.Errorf("unsupported audio: %d Hz, %d channels", rate, channels)
	}
	var header [44]byte
	if _, err = file.Write(header[:]); err != nil {
		return err
	}
	const maxAudioBytes = 256 << 20
	var samples [8192]float32
	var block [len(samples) * 2]byte
	var size uint32
	for {
		n, readErr := stream.Read(samples[:])
		if n > 0 {
			size += uint32(n * 2)
			if size > maxAudioBytes {
				return errors.New("audio clip is too long")
			}
			for i, x := range samples[:n] {
				sample := int16(max(float32(-32768), min(float32(32767), x*32768)))
				binary.LittleEndian.PutUint16(block[2*i:], uint16(sample))
			}
			if _, err = file.Write(block[:2*n]); err != nil {
				return err
			}
		}
		if readErr == io.EOF {
			break
		}
		if readErr != nil {
			return readErr
		}
		if n == 0 {
			return io.ErrNoProgress
		}
	}
	if size == 0 {
		return errors.New("empty audio clip")
	}
	copy(header[:], "RIFF")
	binary.LittleEndian.PutUint32(header[4:], 36+size)
	copy(header[8:], "WAVEfmt ")
	binary.LittleEndian.PutUint32(header[16:], 16)
	binary.LittleEndian.PutUint16(header[20:], 1)
	binary.LittleEndian.PutUint16(header[22:], uint16(channels))
	binary.LittleEndian.PutUint32(header[24:], uint32(rate))
	binary.LittleEndian.PutUint32(header[28:], uint32(rate*channels*2))
	binary.LittleEndian.PutUint16(header[32:], uint16(2*channels))
	binary.LittleEndian.PutUint16(header[34:], 16)
	copy(header[36:], "data")
	binary.LittleEndian.PutUint32(header[40:], size)
	if _, err = file.Seek(0, io.SeekStart); err != nil {
		return err
	}
	_, err = file.Write(header[:])
	return err
}

func waveFile(path string, ogg []byte) error {
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	err = writeWave(f, ogg)
	closeErr := f.Close()
	if err != nil || closeErr != nil {
		_ = os.Remove(path)
		return errors.Join(err, closeErr)
	}
	return nil
}
